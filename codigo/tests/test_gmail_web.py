"""Tests del flujo OAuth de Gmail desde el panel.

No sale a la red ni necesita las librerias de Google: las cuatro funciones de
``ingest/gmail_web.py`` son la costura por donde los tests reemplazan todo lo que
habla con Google. Lo que se verifica es lo que puede fallar de verdad: que el
``state`` este atado al tenant, que no se pueda reusar, que el token quede
cifrado en la base, y que la migracion del token viejo en disco funcione.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from antiphishing.main import app
from antiphishing.models_db import ConnectorState, Mailbox, Message, OAuthState
from antiphishing.persistence import make_vault
from antiphishing.tenancy import TenantScope

from tests.conftest import ANDINA, RIVAS, headers_de

TestClient = pytest.importorskip("fastapi.testclient").TestClient

VERIFIER_FALSO = "verificador-de-pkce-de-prueba"

TOKEN_FALSO = json.dumps(
    {
        "token": "ya29.falso",
        "refresh_token": "1//refresh-falso",
        "client_id": "cliente.apps.googleusercontent.com",
        "client_secret": "secreto",
        "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
    }
)


class CredencialFalsa:
    """Lo minimo que el router usa de un objeto ``Credentials``."""

    refresh_token = "1//refresh-falso"
    token = "ya29.falso"
    valid = True

    def to_json(self) -> str:
        return TOKEN_FALSO


@pytest.fixture
def google_falso(monkeypatch):
    """Reemplaza el canje del codigo, el perfil y la revocacion."""
    from antiphishing.ingest import gmail_web

    llamadas: dict = {"canje": 0, "revocacion": 0, "verifier": None}

    def _url(settings, state, account=""):
        return (
            "https://accounts.google.com/o/oauth2/auth"
            f"?state={state}&redirect_uri={settings.gmail_redirect_uri}"
            "&access_type=offline&prompt=consent",
            VERIFIER_FALSO,
        )

    def _canje(settings, code, state=None, code_verifier=None):
        llamadas["canje"] += 1
        # Google exige el verifier de PKCE: si el callback no lo recupero del
        # state, el canje falla como fallo la primera conexion real.
        if not code_verifier:
            raise RuntimeError("invalid_grant: Missing code verifier")
        llamadas["verifier"] = code_verifier
        if code == "codigo-invalido":
            raise RuntimeError("invalid_grant")
        return CredencialFalsa()

    def _perfil(credenciales):
        return "operaciones@andina.com.ar", "998877"

    def _revocar(credenciales):
        llamadas["revocacion"] += 1
        return True

    monkeypatch.setattr(gmail_web, "build_authorization_url", _url)
    monkeypatch.setattr(gmail_web, "exchange_code", _canje)
    monkeypatch.setattr(gmail_web, "fetch_profile", _perfil)
    monkeypatch.setattr(gmail_web, "revoke_token", _revocar)
    return llamadas


@pytest.fixture
def cliente(con_sesiones, google_falso, monkeypatch):
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield con_sesiones

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _state_vigente(session, tenant_id: str) -> str:
    scope = TenantScope(session, tenant_id)
    fila = scope.first(scope.select(OAuthState).where(OAuthState.used.is_(False)))
    assert fila is not None, "no se creo el state del flujo"
    return fila.state


# --------------------------------------------------------------------------- #
# Inicio del flujo
# --------------------------------------------------------------------------- #


def test_iniciar_oauth_crea_un_state_atado_al_tenant_y_devuelve_la_url(cliente, con_sesiones):
    respuesta = cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(ANDINA),
        json={"account": "Operaciones@Andina.com.ar", "return_to": "onboarding"},
    )
    assert respuesta.status_code == 200, respuesta.text

    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(OAuthState))
    assert fila is not None
    assert fila.tenant_id == ANDINA
    assert fila.return_to == "onboarding"
    assert fila.initiated_by == "duenio@andina.com.ar"
    assert fila.account == "operaciones@andina.com.ar"
    assert fila.used is False

    # El state viaja en la URL de consentimiento: es lo que despues identifica
    # al tenant en el callback, que llega sin sesion.
    assert fila.state in respuesta.json()["authorization_url"]


def test_iniciar_oauth_exige_rol_administrador(cliente, con_sesiones):
    from tests.conftest import crear_cuenta_de_prueba

    lector = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "lector@andina.com.ar")
    negado = cliente.post(
        "/api/connectors/gmail/authorize/start", headers=lector, json={"return_to": "ajustes"}
    )
    assert negado.status_code == 403


# --------------------------------------------------------------------------- #
# Callback
# --------------------------------------------------------------------------- #


def test_el_callback_guarda_el_token_cifrado_en_la_base(cliente, con_sesiones):
    """El token no puede quedar en claro, y tiene que vivir donde lo alcance la baja."""
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(ANDINA),
        json={"return_to": "ajustes"},
    )
    state = _state_vigente(con_sesiones, ANDINA)

    respuesta = cliente.get(
        f"/api/connectors/gmail/callback?state={state}&code=codigo-bueno",
        follow_redirects=False,
    )
    assert respuesta.status_code == 302
    assert "gmail=ok" in respuesta.headers["location"]
    assert "operaciones@andina.com.ar" in respuesta.headers["location"]

    scope = TenantScope(con_sesiones, ANDINA)
    estado = scope.first(scope.select(ConnectorState))
    assert estado is not None
    assert estado.status == "conectado"
    assert estado.account == "operaciones@andina.com.ar"
    # El historyId queda en None a proposito: `sync()` lo lee como "ya hay punto
    # de corte" y arrancaria en modo incremental, con lo cual la primera corrida
    # solo miraria los cambios posteriores a la autorizacion -o sea, nada- y el
    # backfill que alimenta perfiles y grafo no ocurriria nunca. Paso en la
    # primera conexion real: el conector quedaba "conectado" con 0 correos.
    assert estado.history_id is None

    # Cifrado: el JSON del token no aparece en claro en el blob, y solo la boveda
    # del tenant lo abre.
    assert estado.token_blob
    assert b"refresh-falso" not in bytes(estado.token_blob)
    assert make_vault(ANDINA).unseal(bytes(estado.token_blob))["token"] == TOKEN_FALSO

    # La casilla conectada queda vigilada: si no, el motor la trataria de externa.
    casillas = {row.email for row in scope.all(scope.select(Mailbox))}
    assert "operaciones@andina.com.ar" in casillas


def test_el_callback_rechaza_un_state_desconocido_vencido_o_ya_usado(cliente, con_sesiones):
    """Un state no reusable es la defensa contra el replay del callback."""
    # Desconocido.
    desconocido = cliente.get(
        "/api/connectors/gmail/callback?state=tero_inventado&code=x", follow_redirects=False
    )
    assert desconocido.status_code == 302
    assert "motivo=estado_invalido" in desconocido.headers["location"]

    # Ya usado: el segundo intento con el mismo state no vuelve a autorizar.
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(ANDINA),
        json={"return_to": "ajustes"},
    )
    state = _state_vigente(con_sesiones, ANDINA)
    primero = cliente.get(
        f"/api/connectors/gmail/callback?state={state}&code=codigo-bueno", follow_redirects=False
    )
    assert "gmail=ok" in primero.headers["location"]
    repetido = cliente.get(
        f"/api/connectors/gmail/callback?state={state}&code=codigo-bueno", follow_redirects=False
    )
    assert "motivo=estado_invalido" in repetido.headers["location"]

    # Vencido.
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(ANDINA),
        json={"return_to": "ajustes"},
    )
    state_vencido = _state_vigente(con_sesiones, ANDINA)
    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(OAuthState).where(OAuthState.state == state_vencido))
    fila.expires_at = datetime.now() - timedelta(minutes=1)
    con_sesiones.commit()
    vencido = cliente.get(
        f"/api/connectors/gmail/callback?state={state_vencido}&code=codigo-bueno",
        follow_redirects=False,
    )
    assert "motivo=estado_invalido" in vencido.headers["location"]


def test_el_callback_de_un_tenant_no_toca_el_conector_de_otro(cliente, con_sesiones):
    """El aislamiento vale tambien para un endpoint que llega sin sesion."""
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(RIVAS),
        json={"return_to": "ajustes"},
    )
    state = _state_vigente(con_sesiones, RIVAS)
    cliente.get(
        f"/api/connectors/gmail/callback?state={state}&code=codigo-bueno", follow_redirects=False
    )

    de_rivas = TenantScope(con_sesiones, RIVAS)
    assert de_rivas.first(de_rivas.select(ConnectorState)) is not None

    de_andina = TenantScope(con_sesiones, ANDINA)
    assert de_andina.first(de_andina.select(ConnectorState)) is None


def test_el_usuario_que_niega_el_permiso_vuelve_con_un_motivo(cliente, con_sesiones):
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(ANDINA),
        json={"return_to": "onboarding"},
    )
    state = _state_vigente(con_sesiones, ANDINA)
    respuesta = cliente.get(
        f"/api/connectors/gmail/callback?state={state}&error=access_denied",
        follow_redirects=False,
    )
    assert respuesta.status_code == 302
    assert "/onboarding?" in respuesta.headers["location"]
    assert "motivo=acceso_denegado" in respuesta.headers["location"]


# --------------------------------------------------------------------------- #
# Sincronizacion y baja
# --------------------------------------------------------------------------- #


def _conectar(cliente, con_sesiones, tenant_id: str = ANDINA) -> None:
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(tenant_id),
        json={"return_to": "ajustes"},
    )
    state = _state_vigente(con_sesiones, tenant_id)
    cliente.get(
        f"/api/connectors/gmail/callback?state={state}&code=codigo-bueno", follow_redirects=False
    )


def test_sincronizar_sin_autorizacion_es_404(cliente):
    respuesta = cliente.post("/api/connectors/gmail/sync", headers=headers_de(ANDINA), json={})
    assert respuesta.status_code == 404


def test_dos_sincronizaciones_no_se_solapan(cliente, con_sesiones, monkeypatch):
    """El candado por tenant evita dos corridas simultaneas sobre la misma base."""
    from antiphishing.api import routes_connectors

    # La tarea de fondo no debe correr de verdad: no hay Google del otro lado.
    monkeypatch.setattr(routes_connectors, "_sync_en_segundo_plano", lambda *a, **k: None)
    _conectar(cliente, con_sesiones)

    primera = cliente.post("/api/connectors/gmail/sync", headers=headers_de(ANDINA), json={})
    assert primera.status_code == 202, primera.text
    assert primera.json()["status"] == "sincronizando"

    segunda = cliente.post("/api/connectors/gmail/sync", headers=headers_de(ANDINA), json={})
    assert segunda.status_code == 409
    assert "en curso" in segunda.json()["detail"]

    # Se libera el candado para no contaminar otros tests del proceso.
    routes_connectors._candado_de(ANDINA).release()


def test_desconectar_borra_el_token_pero_conserva_los_correos(cliente, con_sesiones):
    """Los correos sostienen los perfiles y el grafo: la baja del conector no los toca."""
    _conectar(cliente, con_sesiones)
    scope = TenantScope(con_sesiones, ANDINA)
    correos_antes = len(scope.all(scope.select(Message)))

    respuesta = cliente.delete("/api/connectors/gmail", headers=headers_de(ANDINA))
    assert respuesta.status_code == 200, respuesta.text

    estado = scope.first(scope.select(ConnectorState))
    assert estado.token_blob is None
    assert estado.status == "desconectado"
    assert estado.account == ""
    assert len(scope.all(scope.select(Message))) == correos_antes


# --------------------------------------------------------------------------- #
# Compatibilidad con el camino por terminal
# --------------------------------------------------------------------------- #


def test_el_token_legado_en_disco_se_migra_a_la_base(two_tenants, tmp_path, monkeypatch):
    """El token que dejo `make gmail-auth` sigue sirviendo, y se muda solo.

    Vivia en un archivo bajo data/gmail_tokens/, que ``DELETE /api/tenant`` no
    alcanzaba: borrar la empresa dejaba el token huerfano en el disco.
    """
    from antiphishing.config import get_settings
    from antiphishing.ingest import gmail

    monkeypatch.setenv("AP_GMAIL_TOKEN_DIR", str(tmp_path))
    get_settings.cache_clear()
    settings = get_settings()

    ruta = gmail._token_path(settings, ANDINA)
    ruta.write_bytes(make_vault(ANDINA).seal({"token": TOKEN_FALSO}))

    blob = gmail._leer_blob(settings, ANDINA)
    assert blob is not None
    assert make_vault(ANDINA).unseal(blob)["token"] == TOKEN_FALSO

    # Migro: la base lo tiene y el archivo ya no existe.
    scope = TenantScope(two_tenants, ANDINA)
    estado = scope.first(scope.select(ConnectorState))
    assert estado is not None and estado.token_blob
    assert not ruta.exists()

    get_settings.cache_clear()


def test_declarar_conector_lleva_la_casilla_en_el_cuerpo(cliente, con_sesiones):
    """La direccion de correo es un dato personal: no viaja en la query string."""
    respuesta = cliente.post(
        "/api/connectors/gmail/declare",
        headers=headers_de(ANDINA),
        json={"account": "Pagos@Andina.com.ar"},
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["account"] == "pagos@andina.com.ar"
    assert respuesta.json()["status"] == "pendiente de autorizacion"

    invalido = cliente.post(
        "/api/connectors/imap/declare", headers=headers_de(ANDINA), json={"account": "x@y.com"}
    )
    assert invalido.status_code == 422


def test_el_verifier_de_pkce_se_guarda_y_se_usa_en_el_canje(cliente, con_sesiones, google_falso):
    """Regresion de la primera conexion real, que fallo con "Missing code verifier".

    La libreria de Google activa PKCE por defecto: genera el ``code_verifier`` al
    armar la URL de consentimiento y Google lo exige al canjear el codigo. Pero el
    canje ocurre en OTRO request, con otra instancia del ``Flow``, asi que el
    verifier hay que persistirlo con el ``state``. La primera version no lo hacia y
    Google rechazaba todas las autorizaciones.
    """
    cliente.post(
        "/api/connectors/gmail/authorize/start",
        headers=headers_de(ANDINA),
        json={"return_to": "ajustes"},
    )

    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(OAuthState))
    assert fila.code_verifier == VERIFIER_FALSO, "el verifier no quedo guardado con el state"

    respuesta = cliente.get(
        f"/api/connectors/gmail/callback?state={fila.state}&code=codigo-bueno",
        follow_redirects=False,
    )
    assert "gmail=ok" in respuesta.headers["location"]
    assert google_falso["verifier"] == VERIFIER_FALSO, "el canje no recibio el verifier"
