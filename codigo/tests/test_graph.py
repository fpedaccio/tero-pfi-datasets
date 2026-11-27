"""Tests del conector de Outlook y Microsoft 365 (Microsoft Graph).

No salen a la red: ``graph._enviar`` es la costura por donde pasa todo pedido a
Microsoft, y ``graph._dormir`` la de las esperas. ``GraphFalso`` responde como
lo haria Graph para una casilla con un par de correos, y anota cada pedido para
poder verificar que se mando (el verifier de PKCE, el deltaLink, el Retry-After).
"""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import pytest
from antiphishing.main import app
from antiphishing.models_db import ConnectorState, Message, OAuthState
from antiphishing.persistence import make_vault
from antiphishing.tenancy import TenantScope

from tests.conftest import ANDINA, headers_de

TestClient = pytest.importorskip("fastapi.testclient").TestClient

CASILLA = "pagos@andina.com.ar"
DELTA_1 = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=uno"
DELTA_2 = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta?$deltatoken=dos"


def _mime(asunto: str, remitente: str = "Marisa Lopez <marisa@quimicadelsur.com.ar>") -> bytes:
    mensaje = EmailMessage()
    mensaje["From"] = remitente
    mensaje["To"] = CASILLA
    mensaje["Subject"] = asunto
    mensaje["Date"] = "Wed, 04 Nov 2026 10:15:00 -0300"
    mensaje["Message-ID"] = f"<{abs(hash(asunto))}@quimicadelsur.com.ar>"
    mensaje["Authentication-Results"] = "mx; spf=pass; dkim=pass; dmarc=pass"
    mensaje.set_content(f"Hola, te escribo por {asunto.lower()}. Saludos.")
    return mensaje.as_bytes()


class Respuesta:
    def __init__(self, status_code=200, datos=None, contenido=b"", headers=None):
        self.status_code = status_code
        self._datos = datos
        self.content = contenido
        self.headers = headers or {}

    def json(self):
        if self._datos is None:
            raise ValueError("sin JSON")
        return self._datos


class GraphFalso:
    """Microsoft de mentira: token, perfil, consulta delta y MIME."""

    def __init__(self) -> None:
        self.pedidos: list[tuple[str, str, dict]] = []
        ahora = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.mensajes = {
            "AAMk-1": (_mime("Factura de octubre"), ahora),
            "AAMk/2+": (_mime("Cambio de cuenta bancaria"), ahora),
        }
        # Respuestas que se consumen antes que las normales, en orden.
        self.encoladas: list[Respuesta] = []
        self.delta_incremental: list[dict] = []
        self.refresh_tokens_emitidos = 0

    def __call__(self, metodo: str, url: str, **kwargs):
        self.pedidos.append((metodo, url, kwargs))
        if self.encoladas:
            return self.encoladas.pop(0)

        if url.endswith("/oauth2/v2.0/token"):
            self.refresh_tokens_emitidos += 1
            return Respuesta(
                datos={
                    "access_token": f"acceso-{self.refresh_tokens_emitidos}",
                    "refresh_token": f"refresh-{self.refresh_tokens_emitidos}",
                    "expires_in": 3600,
                    "scope": "Mail.Read User.Read offline_access",
                }
            )
        if "/me?" in url:
            return Respuesta(datos={"mail": None, "userPrincipalName": "Pagos@Andina.com.ar"})
        if url.endswith("/$value"):
            for id_, (mime, _) in self.mensajes.items():
                if url.endswith(f"/messages/{_quitar(id_)}/$value"):
                    return Respuesta(contenido=mime)
            return Respuesta(status_code=404, datos={"error": {"code": "ErrorItemNotFound"}})
        if url == DELTA_1:
            return Respuesta(datos={"value": self.delta_incremental, "@odata.deltaLink": DELTA_2})
        if "/messages/delta" in url:
            return Respuesta(
                datos={
                    "value": [
                        {"id": id_, "receivedDateTime": fecha, "conversationId": "conv-1"}
                        for id_, (_, fecha) in self.mensajes.items()
                    ]
                    + [{"id": "borrado", "@removed": {"reason": "deleted"}}],
                    "@odata.deltaLink": DELTA_1,
                }
            )
        raise AssertionError(f"pedido inesperado a Graph: {metodo} {url}")

    def urls(self) -> list[str]:
        return [url for _, url, _ in self.pedidos]


def _quitar(id_: str) -> str:
    from urllib.parse import quote

    return quote(id_, safe="")


@pytest.fixture
def graph_falso(monkeypatch):
    from antiphishing.ingest import graph

    falso = GraphFalso()
    esperas: list[float] = []
    monkeypatch.setattr(graph, "_enviar", falso)
    monkeypatch.setattr(graph, "_dormir", esperas.append)
    falso.esperas = esperas
    return falso


@pytest.fixture
def configurado(monkeypatch):
    from antiphishing.config import get_settings

    monkeypatch.setenv("AP_MS_CLIENT_ID", "cliente-de-prueba")
    monkeypatch.setenv("AP_MS_CLIENT_SECRET", "secreto-de-prueba")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture
def cliente(con_sesiones, graph_falso, configurado):
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield con_sesiones

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _conectar(cliente, session) -> str:
    """Recorre el flujo completo y devuelve el state usado."""
    inicio = cliente.post(
        "/api/connectors/outlook/authorize/start",
        headers=headers_de(ANDINA),
        json={"account": CASILLA, "return_to": "ajustes"},
    )
    assert inicio.status_code == 200, inicio.text
    state = parse_qs(urlparse(inicio.json()["authorization_url"]).query)["state"][0]
    vuelta = cliente.get(
        f"/api/connectors/outlook/callback?state={state}&code=codigo-bueno",
        follow_redirects=False,
    )
    assert "outlook=ok" in vuelta.headers["location"], vuelta.headers["location"]
    session.expire_all()
    return state


def _estado(session) -> ConnectorState:
    session.expire_all()
    scope = TenantScope(session, ANDINA)
    return scope.first(scope.select(ConnectorState).where(ConnectorState.provider == "outlook"))


# --------------------------------------------------------------------------- #
# Autorizacion
# --------------------------------------------------------------------------- #


def test_el_challenge_de_pkce_es_s256_segun_el_rfc_7636():
    from antiphishing.ingest import graph

    # Vector del Apendice B del RFC 7636.
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert graph.code_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert 43 <= len(graph.nuevo_code_verifier()) <= 128


def test_sin_app_registrada_el_inicio_responde_409_con_los_pasos(
    con_sesiones, graph_falso, monkeypatch
):
    from antiphishing.config import get_settings
    from antiphishing.db import get_db

    # Vacias a proposito: la variable de entorno le gana al .env, y el .env de
    # quien corre los tests puede tener una app registrada de verdad.
    monkeypatch.setenv("AP_MS_CLIENT_ID", "")
    monkeypatch.setenv("AP_MS_CLIENT_SECRET", "")
    get_settings.cache_clear()
    app.dependency_overrides[get_db] = lambda: (yield con_sesiones)
    try:
        with TestClient(app) as client:
            respuesta = client.post(
                "/api/connectors/outlook/authorize/start",
                headers=headers_de(ANDINA),
                json={"return_to": "ajustes"},
            )
    finally:
        app.dependency_overrides.clear()
    assert respuesta.status_code == 409
    assert "Entra ID" in respuesta.json()["detail"]
    assert "Mail.Read" in respuesta.json()["detail"]


def test_la_url_lleva_state_challenge_y_solo_permisos_de_lectura(cliente, con_sesiones):
    from antiphishing.ingest import graph

    respuesta = cliente.post(
        "/api/connectors/outlook/authorize/start",
        headers=headers_de(ANDINA),
        json={"account": "Pagos@Andina.com.ar", "return_to": "onboarding"},
    )
    assert respuesta.status_code == 200, respuesta.text
    url = urlparse(respuesta.json()["authorization_url"])
    params = {k: v[0] for k, v in parse_qs(url.query).items()}

    assert url.netloc == "login.microsoftonline.com"
    assert url.path == "/common/oauth2/v2.0/authorize"
    assert set(params["scope"].split()) == {"offline_access", "Mail.Read", "User.Read"}
    assert params["code_challenge_method"] == "S256"
    assert params["login_hint"] == "pagos@andina.com.ar"

    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(OAuthState))
    assert fila.provider == "outlook"
    assert fila.state == params["state"]
    assert fila.return_to == "onboarding"
    # El verifier queda con el state, y el challenge de la URL es el suyo.
    assert graph.code_challenge(fila.code_verifier) == params["code_challenge"]


def test_el_callback_canjea_con_el_verifier_y_guarda_el_token_cifrado(
    cliente, con_sesiones, graph_falso
):
    _conectar(cliente, con_sesiones)

    canje = next(kw for _, url, kw in graph_falso.pedidos if url.endswith("/token"))
    assert canje["data"]["grant_type"] == "authorization_code"
    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(OAuthState))
    assert canje["data"]["code_verifier"] == fila.code_verifier

    estado = _estado(con_sesiones)
    assert estado.status == "conectado"
    assert estado.account == "pagos@andina.com.ar"
    assert estado.delta_link is None
    # Cifrado: el blob no contiene los tokens en claro, y el vault del tenant si
    # los recupera.
    assert b"refresh-1" not in bytes(estado.token_blob)
    credencial = json.loads(make_vault(ANDINA).unseal(bytes(estado.token_blob))["token"])
    assert credencial["refresh_token"] == "refresh-1"


def test_el_state_es_de_un_solo_uso(cliente, con_sesiones):
    state = _conectar(cliente, con_sesiones)
    repetido = cliente.get(
        f"/api/connectors/outlook/callback?state={state}&code=otro", follow_redirects=False
    )
    assert "motivo=estado_invalido" in repetido.headers["location"]


def test_un_state_de_gmail_no_sirve_en_el_callback_de_outlook(cliente, con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    scope.add(
        OAuthState(
            state="state-de-gmail",
            provider="gmail",
            expires_at=datetime.now() + timedelta(minutes=5),
        )
    )
    con_sesiones.commit()

    respuesta = cliente.get(
        "/api/connectors/outlook/callback?state=state-de-gmail&code=x", follow_redirects=False
    )
    assert "motivo=estado_invalido" in respuesta.headers["location"]


# --------------------------------------------------------------------------- #
# Sincronizacion
# --------------------------------------------------------------------------- #


def test_la_primera_ronda_carga_por_fecha_y_guarda_el_delta_link(
    cliente, con_sesiones, graph_falso, configurado
):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    resumen = graph.sync(ANDINA, settings=configurado)

    assert resumen.get("error") is None, resumen
    assert resumen["modo"] == "completo"
    assert resumen["traidos"] == 2
    assert resumen["casilla"] == "pagos@andina.com.ar"

    delta = next(url for url in graph_falso.urls() if "/messages/delta" in url)
    assert "receivedDateTime+ge+" in delta
    # El id con "/" y "+" viaja escapado en la URL del MIME.
    assert any(url.endswith("/messages/AAMk%2F2%2B/$value") for url in graph_falso.urls())

    assert _estado(con_sesiones).delta_link == DELTA_1
    scope = TenantScope(con_sesiones, ANDINA)
    asuntos = {
        m.subject for m in scope.all(scope.select(Message).where(Message.source == "outlook"))
    }
    assert asuntos == {"Factura de octubre", "Cambio de cuenta bancaria"}


def test_la_ronda_siguiente_pide_el_delta_link(cliente, con_sesiones, graph_falso, configurado):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    graph.sync(ANDINA, settings=configurado)
    graph_falso.pedidos.clear()

    resumen = graph.sync(ANDINA, settings=configurado)
    assert resumen["modo"] == "incremental"
    assert resumen["traidos"] == 0
    assert DELTA_1 in graph_falso.urls()
    assert _estado(con_sesiones).delta_link == DELTA_2


def test_si_el_delta_link_vencio_se_rehace_por_fecha(
    cliente, con_sesiones, graph_falso, configurado
):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    graph.sync(ANDINA, settings=configurado)
    graph_falso.pedidos.clear()

    graph_falso.encoladas = [
        Respuesta(datos={"mail": CASILLA}),
        Respuesta(status_code=410, datos={"error": {"code": "SyncStateNotFound"}}),
    ]
    resumen = graph.sync(ANDINA, settings=configurado)

    assert resumen["modo"] == "completo"
    assert any("receivedDateTime+ge+" in url for url in graph_falso.urls())
    assert _estado(con_sesiones).delta_link == DELTA_1
    # La deduplicacion vuelve idempotente el repaso: no hay correos repetidos.
    scope = TenantScope(con_sesiones, ANDINA)
    assert len(scope.all(scope.select(Message).where(Message.source == "outlook"))) == 2


def test_ante_un_429_se_espera_lo_que_dice_retry_after(
    cliente, con_sesiones, graph_falso, configurado
):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    graph_falso.encoladas.append(Respuesta(status_code=429, headers={"Retry-After": "7"}))
    resumen = graph.sync(ANDINA, settings=configurado)

    assert resumen.get("error") is None, resumen
    assert graph_falso.esperas == [7.0]
    assert resumen["traidos"] == 2


def test_si_el_limite_persiste_la_ronda_corta_sin_avanzar_el_corte(
    cliente, con_sesiones, graph_falso, configurado
):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    graph.sync(ANDINA, settings=configurado)
    graph_falso.delta_incremental = [
        {"id": "AAMk-1", "receivedDateTime": "2026-11-05T12:00:00Z", "conversationId": "c"}
    ]
    # Pasa la consulta delta y el limite cae sobre la descarga del MIME.
    graph_falso.encoladas = [
        Respuesta(datos={"mail": CASILLA}),
        Respuesta(datos={"value": graph_falso.delta_incremental, "@odata.deltaLink": DELTA_2}),
    ] + [Respuesta(status_code=503, headers={"Retry-After": "1"}) for _ in range(graph.INTENTOS)]

    resumen = graph.sync(ANDINA, settings=configurado)

    assert "limitando" in resumen["error"]
    assert len(graph_falso.esperas) == graph.INTENTOS - 1
    estado = _estado(con_sesiones)
    assert estado.delta_link == DELTA_1, "el corte avanzo pese al limite"
    # No es un problema de autorizacion: el conector sigue conectado.
    assert estado.status == "conectado"
    assert "limitando" in estado.last_error


def test_el_token_vencido_se_renueva_y_se_guarda_el_refresh_rotado(
    cliente, con_sesiones, graph_falso, configurado
):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    vencida = {
        "access_token": "viejo",
        "refresh_token": "refresh-1",
        "expires_at": (datetime.now() - timedelta(minutes=5)).isoformat(),
        "scope": "Mail.Read",
    }
    graph.store_credentials(ANDINA, vencida)

    credencial = graph.load_credentials(configurado, ANDINA)

    renovacion = [kw for _, url, kw in graph_falso.pedidos if url.endswith("/token")][-1]
    assert renovacion["data"]["grant_type"] == "refresh_token"
    assert renovacion["data"]["refresh_token"] == "refresh-1"
    assert credencial["refresh_token"] == "refresh-2"
    guardada = json.loads(
        make_vault(ANDINA).unseal(bytes(_estado(con_sesiones).token_blob))["token"]
    )
    assert guardada["refresh_token"] == "refresh-2"


# --------------------------------------------------------------------------- #
# Rutas de sincronizacion y baja
# --------------------------------------------------------------------------- #


def test_el_candado_es_compartido_con_gmail(cliente, con_sesiones):
    from antiphishing.api import routes_connectors

    _conectar(cliente, con_sesiones)
    candado = routes_connectors._candado_de(ANDINA)
    assert candado.acquire(blocking=False)  # una sincronizacion de Gmail en curso
    try:
        respuesta = cliente.post(
            "/api/connectors/outlook/sync", headers=headers_de(ANDINA), json={}
        )
        assert respuesta.status_code == 409
        assert "en curso" in respuesta.json()["detail"]
    finally:
        candado.release()


def test_desconectar_borra_el_token_y_conserva_los_correos(
    cliente, con_sesiones, graph_falso, configurado
):
    from antiphishing.ingest import graph

    _conectar(cliente, con_sesiones)
    graph.sync(ANDINA, settings=configurado)
    scope = TenantScope(con_sesiones, ANDINA)
    correos_antes = len(scope.all(scope.select(Message)))

    respuesta = cliente.delete("/api/connectors/outlook", headers=headers_de(ANDINA))
    assert respuesta.status_code == 200, respuesta.text

    estado = _estado(con_sesiones)
    assert estado.token_blob is None
    assert estado.delta_link is None
    assert estado.status == "desconectado"
    assert len(scope.all(scope.select(Message))) == correos_antes


def test_el_listado_de_conectores_incluye_outlook(cliente, con_sesiones):
    _conectar(cliente, con_sesiones)
    conectores = cliente.get("/api/connectors", headers=headers_de(ANDINA)).json()
    outlook = next(c for c in conectores if c["provider"] == "outlook")
    assert outlook["status"] == "conectado"
    assert outlook["account"] == "pagos@andina.com.ar"
    assert outlook["writes_labels"] is False


# --------------------------------------------------------------------------- #
# Paridad con Gmail (RNF-10)
# --------------------------------------------------------------------------- #


class _GmailFalso:
    """Lo minimo de ``googleapiclient`` que usa ``GmailSource.fetch``."""

    def __init__(self, raw: bytes, recibido: datetime) -> None:
        self._raw = raw
        self._recibido = recibido

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, **_):
        return _Ejecutable({"messages": [{"id": "g-1"}]})

    def get(self, **_):
        return _Ejecutable(
            {
                "raw": base64.urlsafe_b64encode(self._raw).decode("ascii"),
                "threadId": "hilo-1",
                "internalDate": str(int(self._recibido.timestamp() * 1000)),
                "labelIds": ["INBOX"],
            }
        )


class _Ejecutable:
    def __init__(self, datos):
        self._datos = datos

    def execute(self):
        return self._datos


def test_el_mismo_mensaje_por_gmail_y_por_graph_da_el_mismo_correo_normalizado(
    two_tenants, graph_falso, configurado
):
    from antiphishing.ingest import graph
    from antiphishing.ingest.gmail import GmailSource

    raw = _mime("Cambio de cuenta bancaria", "Martin Bilbao <mbilbao@gmail.com>")
    recibido = datetime(2026, 11, 4, 13, 16, tzinfo=UTC)

    gmail = GmailSource(ANDINA, configurado, credentials=object())
    gmail._service = _GmailFalso(raw, recibido)
    gmail._address = CASILLA
    por_gmail = list(gmail.fetch(since=datetime(2026, 11, 1)))

    graph_falso.mensajes = {"o-1": (raw, recibido.strftime("%Y-%m-%dT%H:%M:%SZ"))}
    outlook = graph.GraphSource(ANDINA, {"access_token": "x", "refresh_token": "y"}, configurado)
    outlook._address = CASILLA
    por_graph = [replace(e, thread_id="hilo-1") for e in outlook.fetch(since=datetime(2026, 11, 1))]

    assert len(por_gmail) == len(por_graph) == 1
    assert por_gmail[0].source == "gmail" and por_graph[0].source == "outlook"
    # Fuera del nombre de la fuente, el motor recibe exactamente lo mismo.
    assert replace(por_gmail[0], source="-") == replace(por_graph[0], source="-")
