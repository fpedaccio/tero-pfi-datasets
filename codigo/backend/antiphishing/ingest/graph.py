"""Conector con Outlook y Microsoft 365 via Microsoft Graph.

Es el mismo recorrido que el conector de Gmail (``gmail.py``) sobre la API de
Microsoft, y cubre las dos clases de cuenta que aparecieron en el trabajo de
campo: las de trabajo o escuela de Microsoft 365 y las personales de Outlook
(outlook.com, hotmail.com). La autoridad ``common`` acepta las dos.

    AP_MS_CLIENT_ID=...  AP_MS_CLIENT_SECRET=...   # app registrada en Entra ID
    Conectar desde Ajustes                           # OAuth en el navegador
    make outlook-sync                                # ingesta incremental

**Solo lectura.** Los permisos delegados son ``Mail.Read`` (leer el correo),
``User.Read`` (saber que casilla se autorizo) y ``offline_access`` (el refresh
token, sin el cual la conexion moriria en una hora). Ninguno permite escribir
ni mover nada en la casilla.

**OAuth con PKCE (S256) y ``state`` de un solo uso**, igual que Gmail: el
``state`` es la fila ``OAuthState`` que crea el router, y el ``code_verifier``
viaja guardado en esa misma fila hasta el callback. A diferencia de la libreria
de Google, aca no hay libreria que lo genere: lo genera este modulo.

**El token se guarda cifrado** con la clave derivada del tenant, en
``ConnectorState.token_blob``. Microsoft rota el refresh token en cada
renovacion, asi que cada renovacion vuelve a persistirlo: quedarse con el viejo
haria fallar la siguiente.

**Sincronizacion por consulta delta** sobre la Bandeja de entrada. La primera
ronda pide los ultimos N dias (``$filter`` por ``receivedDateTime``) y termina
con un ``@odata.deltaLink`` que se guarda; las siguientes piden ese enlace y
reciben solo lo nuevo. Si el enlace vencio (Graph responde 410), se rehace la
carga por fecha: la deduplicacion del pipeline vuelve idempotente el repaso.

**Cada mensaje se baja completo en MIME** (``/me/messages/{id}/$value``) y pasa
por ``normalize_raw_bytes``, el mismo componente que normaliza el ``raw`` de
Gmail (RNF-10). Ningun campo del motor sale del JSON de Graph salvo la fecha de
recepcion y el id de conversacion, que son metadatos del proveedor y no del
mensaje.

**Limites del proveedor.** Ante 429, 503 o 504 se espera lo que dice
``Retry-After`` y se reintenta; si el limite persiste, la ronda corta con
``GraphThrottled`` **antes** de ingerir nada y sin tocar el ``deltaLink``, asi
que la ronda siguiente retoma desde el mismo punto.

``_enviar`` y ``_dormir`` son la costura de testeo: todo lo que sale a la red
pasa por la primera, toda espera por la segunda.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlencode

from antiphishing.config import Settings, get_settings
from antiphishing.db import create_all, session_scope
from antiphishing.ingest.base import NormalizedEmail
from antiphishing.models_db import ConnectorState, Mailbox, Tenant
from antiphishing.persistence import make_vault
from antiphishing.preprocess.mime import normalize_raw_bytes
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)

PROVIDER = "outlook"

AUTHORITY = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com/v1.0"

# Permisos delegados. Graph los pide por nombre corto; offline_access es el que
# hace que el canje devuelva un refresh token.
SCOPES = ("offline_access", "Mail.Read", "User.Read")

# Estados con los que Microsoft avisa que hay que bajar el ritmo.
ESTADOS_DE_LIMITE = frozenset({429, 503, 504})
INTENTOS = 4
ESPERA_MAXIMA_S = 60.0
TAMANO_DE_PAGINA = 50

_MISSING_CONFIG = (
    "Falta registrar la aplicacion en Microsoft Entra ID.\n\n"
    "Pasos en portal.azure.com -> Microsoft Entra ID -> App registrations:\n"
    "  1. Nueva registracion. Tipo de cuentas: cualquier directorio y cuentas\n"
    "     personales de Microsoft.\n"
    "  2. URI de redireccion (Web), exactamente:\n"
    "     {redirect_uri}\n"
    "  3. Permisos delegados de Microsoft Graph: Mail.Read, User.Read y\n"
    "     offline_access.\n"
    "  4. Crear un client secret.\n"
    "  5. Poner AP_MS_CLIENT_ID y AP_MS_CLIENT_SECRET en el .env.\n"
)


class GraphNotConfigured(RuntimeError):
    """Falta la app registrada en Entra ID o la autorizacion del usuario."""


class GraphThrottled(RuntimeError):
    """Microsoft sigue limitando las solicitudes despues de los reintentos."""


class GraphError(RuntimeError):
    """Respuesta inesperada de Graph. El mensaje lleva el codigo, nunca el cuerpo."""


class _DeltaVencido(Exception):
    """El deltaLink guardado ya no sirve: hay que rehacer la carga por fecha."""


_SAFE_ERROR_TYPES = (GraphNotConfigured, GraphThrottled, GraphError, PermissionError, ValueError)


def _safe_error(exc: BaseException, limit: int = 200) -> str:
    """Igual que ``gmail._safe_error``: el mensaje de los errores propios, el
    tipo de cualquier otro (puede arrastrar la URL con el token o datos del
    correo)."""
    if isinstance(exc, _SAFE_ERROR_TYPES):
        return str(exc)[:limit]
    return (
        f"{type(exc).__name__} (detalle omitido: puede contener datos del correo; "
        f"ver el log de depuracion)"
    )


# --------------------------------------------------------------------------- #
# HTTP: la costura de testeo y los reintentos
# --------------------------------------------------------------------------- #


def _enviar(metodo: str, url: str, **kwargs):
    """Unico punto que sale a la red. Los tests lo reemplazan."""
    import requests

    return requests.request(metodo, url, timeout=30, **kwargs)


def _dormir(segundos: float) -> None:
    time.sleep(segundos)


def _espera(respuesta, intento: int) -> float:
    """Segundos a esperar antes del proximo intento.

    Manda ``Retry-After`` cuando viene en segundos, que es como lo manda Graph.
    Sin el (o con una fecha HTTP, que Graph no usa) se cae a una espera
    exponencial. El tope evita que un valor absurdo deje colgado al worker.
    """
    valor = (getattr(respuesta, "headers", None) or {}).get("Retry-After", "")
    try:
        segundos = float(valor)
    except (TypeError, ValueError):
        segundos = float(2**intento)
    return max(0.0, min(segundos, ESPERA_MAXIMA_S))


def _solicitar(metodo: str, url: str, **kwargs):
    """``_enviar`` con reintentos ante los limites de Microsoft.

    Devuelve la respuesta en cualquier otro estado -incluidos los errores-, y
    deja que quien llama decida. Si los reintentos se agotan, ``GraphThrottled``.
    """
    for intento in range(INTENTOS):
        respuesta = _enviar(metodo, url, **kwargs)
        if respuesta.status_code not in ESTADOS_DE_LIMITE:
            return respuesta
        if intento < INTENTOS - 1:
            espera = _espera(respuesta, intento)
            logger.info(
                "Graph limito la solicitud (%s); reintento en %.0f s",
                respuesta.status_code,
                espera,
            )
            _dormir(espera)
    raise GraphThrottled(
        "Microsoft sigue limitando las solicitudes. La ronda se corto sin avanzar "
        "el punto de corte; la proxima retoma desde el mismo lugar."
    )


def _codigo_de_error(respuesta) -> str:
    try:
        return str((respuesta.json().get("error") or {}).get("code") or "")
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
# OAuth con PKCE
# --------------------------------------------------------------------------- #


def _exigir_configuracion(settings: Settings) -> None:
    if not settings.ms_client_id or not settings.ms_client_secret:
        raise GraphNotConfigured(_MISSING_CONFIG.format(redirect_uri=settings.ms_redirect_uri))


def _endpoint(settings: Settings, nombre: str) -> str:
    return f"{AUTHORITY}/{settings.ms_authority_tenant}/oauth2/v2.0/{nombre}"


def nuevo_code_verifier() -> str:
    """Verifier de PKCE: 86 caracteres del alfabeto que admite el RFC 7636."""
    return secrets.token_urlsafe(64)


def code_challenge(verifier: str) -> str:
    """``BASE64URL(SHA256(verifier))`` sin relleno: el metodo S256."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_authorization_url(settings: Settings, state: str, account: str = "") -> tuple[str, str]:
    """URL de consentimiento de Microsoft y el ``code_verifier`` que le toca.

    Mismo contrato que ``gmail_web.build_authorization_url``: el verifier se
    guarda con el ``state`` porque el canje ocurre en otro request.
    """
    _exigir_configuracion(settings)
    verifier = nuevo_code_verifier()
    params = {
        "client_id": settings.ms_client_id,
        "response_type": "code",
        "redirect_uri": settings.ms_redirect_uri,
        "response_mode": "query",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": code_challenge(verifier),
        "code_challenge_method": "S256",
        # Quien tiene varias cuentas abiertas elige con cual autorizar, en vez
        # de que Microsoft use la ultima sin preguntar.
        "prompt": "select_account",
    }
    if account:
        params["login_hint"] = account
    return f"{_endpoint(settings, 'authorize')}?{urlencode(params)}", verifier


def _credencial_desde(datos: dict, anterior: dict | None = None) -> dict:
    """Lo que se guarda cifrado: tokens y vencimiento, nada mas.

    Si la renovacion no trae refresh token nuevo se conserva el anterior; si lo
    trae, gana el nuevo (Microsoft lo rota).
    """
    vence = datetime.now() + timedelta(seconds=int(datos.get("expires_in") or 3600))
    return {
        "access_token": datos["access_token"],
        "refresh_token": datos.get("refresh_token") or (anterior or {}).get("refresh_token", ""),
        # Un minuto de margen: mejor renovar antes que recibir un 401 a mitad
        # de una pagina del delta.
        "expires_at": (vence - timedelta(seconds=60)).isoformat(timespec="seconds"),
        "scope": datos.get("scope", " ".join(SCOPES)),
    }


def _pedir_token(settings: Settings, cuerpo: dict) -> dict:
    _exigir_configuracion(settings)
    respuesta = _solicitar(
        "POST",
        _endpoint(settings, "token"),
        data={
            "client_id": settings.ms_client_id,
            "client_secret": settings.ms_client_secret,
            "scope": " ".join(SCOPES),
            **cuerpo,
        },
    )
    if respuesta.status_code != 200:
        codigo = _codigo_de_error(respuesta) or str(respuesta.status_code)
        raise GraphError(f"Microsoft rechazo el pedido de token ({codigo}).")
    return respuesta.json()


def exchange_code(settings: Settings, code: str, code_verifier: str | None) -> dict:
    """Canjea el ``code`` del callback por tokens. Sin verifier no hay canje."""
    if not code_verifier:
        raise GraphError("Falta el code_verifier de PKCE del flujo.")
    datos = _pedir_token(
        settings,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.ms_redirect_uri,
            "code_verifier": code_verifier,
        },
    )
    if not datos.get("refresh_token"):
        # Sin refresh token la conexion muere en una hora sin que nada lo
        # explique. Pasa si la app no pidio offline_access.
        raise GraphError("Microsoft no devolvio refresh token: falta offline_access.")
    return _credencial_desde(datos)


def refresh_credentials(settings: Settings, credencial: dict) -> dict:
    """Renueva el access token. El refresh token rotado viene en la respuesta."""
    try:
        datos = _pedir_token(
            settings,
            {"grant_type": "refresh_token", "refresh_token": credencial.get("refresh_token", "")},
        )
    except GraphError as exc:
        raise GraphNotConfigured(
            "La autorizacion de Outlook vencio o se retiro: reconectar desde Ajustes."
        ) from exc
    return _credencial_desde(datos, anterior=credencial)


def fetch_profile(credencial: dict) -> str:
    """Casilla autorizada. Las cuentas personales suelen no tener ``mail``."""
    respuesta = _solicitar(
        "GET",
        f"{GRAPH}/me?$select=mail,userPrincipalName",
        headers={"Authorization": f"Bearer {credencial['access_token']}"},
    )
    if respuesta.status_code != 200:
        raise GraphError(f"No se pudo leer el perfil de la cuenta ({respuesta.status_code}).")
    datos = respuesta.json()
    return str(datos.get("mail") or datos.get("userPrincipalName") or "").strip().lower()


# --------------------------------------------------------------------------- #
# Token cifrado
# --------------------------------------------------------------------------- #


def _estado(scope: TenantScope) -> ConnectorState | None:
    return scope.first(scope.select(ConnectorState).where(ConnectorState.provider == PROVIDER))


def store_credentials(tenant_id: str, credencial: dict, session=None) -> None:
    """Guarda el token cifrado con la clave del tenant.

    Con ``session`` escribe en esa transaccion (el callback guarda token y
    estado juntos); sin ella abre la suya, que es el camino de la renovacion.
    """
    blob = make_vault(tenant_id).seal({"token": json.dumps(credencial)})

    def _escribir(sesion) -> None:
        scope = TenantScope(sesion, tenant_id)
        estado = _estado(scope)
        if estado is None:
            estado = ConnectorState(provider=PROVIDER, status="conectado")
            scope.add(estado)
        estado.token_blob = blob

    if session is not None:
        _escribir(session)
        return
    with session_scope() as propia:
        _escribir(propia)


def load_credentials(settings: Settings, tenant_id: str) -> dict:
    """Descifra el token del tenant y lo renueva si vencio."""
    with session_scope() as session:
        estado = _estado(TenantScope(session, tenant_id))
        blob = bytes(estado.token_blob) if estado is not None and estado.token_blob else None
    if blob is None:
        raise GraphNotConfigured(
            f"El tenant {tenant_id} no tiene autorizacion de Outlook. Conectar desde Ajustes."
        )

    credencial = json.loads(make_vault(tenant_id).unseal(blob)["token"])
    if datetime.fromisoformat(credencial["expires_at"]) <= datetime.now():
        credencial = refresh_credentials(settings, credencial)
        store_credentials(tenant_id, credencial)
    return credencial


# --------------------------------------------------------------------------- #
# Fuente
# --------------------------------------------------------------------------- #


def _a_hora_local(valor: str | None) -> datetime:
    """``receivedDateTime`` de Graph (UTC, con Z) a la convencion naive local de db.py."""
    if not valor:
        return datetime.now()
    return datetime.fromisoformat(valor.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)


class GraphSource:
    """Fuente de correo respaldada por Microsoft Graph.

    No toca la base salvo para persistir un token renovado, y eso lo hace en su
    propia transaccion: por eso ``sync()`` trae todo **antes** de abrir la suya
    (ver la nota de SQLite en ``GmailSource.__init__``).
    """

    name = PROVIDER

    def __init__(self, tenant_id: str, credencial: dict, settings: Settings | None = None) -> None:
        self.tenant_id = tenant_id
        self._settings = settings or get_settings()
        self._credencial = credencial
        self._address: str | None = None

    def _get(self, url: str, **cabeceras: str):
        """GET autenticado. Ante un 401 renueva el token una vez y reintenta:
        un backfill largo puede durar mas que el access token."""
        for renovado in (False, True):
            respuesta = _solicitar(
                "GET",
                url,
                headers={
                    "Authorization": f"Bearer {self._credencial['access_token']}",
                    **cabeceras,
                },
            )
            if respuesta.status_code != 401 or renovado:
                return respuesta
            self._credencial = refresh_credentials(self._settings, self._credencial)
            store_credentials(self.tenant_id, self._credencial)
        return respuesta  # pragma: no cover - el bucle siempre retorna

    @property
    def address(self) -> str:
        if self._address is None:
            self._address = fetch_profile(self._credencial)
        return self._address

    @staticmethod
    def url_delta_inicial(desde: datetime) -> str:
        """Primera pagina del delta: la Bandeja de entrada desde una fecha."""
        corte = desde.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        params = {
            "$select": "id,receivedDateTime,conversationId,isDraft",
            "$filter": f"receivedDateTime ge {corte}",
        }
        return f"{GRAPH}/me/mailFolders/inbox/messages/delta?{urlencode(params)}"

    def cambios(
        self, enlace: str | None, desde: datetime, limit: int | None = None
    ) -> tuple[list[dict], str | None]:
        """Mensajes nuevos desde ``enlace`` (o desde ``desde`` si no hay), y el
        nuevo punto de corte.

        El corte es el ``@odata.deltaLink`` de la ultima pagina. Si ``limit``
        corta la ronda antes, es el ``@odata.nextLink`` de la pagina siguiente:
        se corta siempre en un borde de pagina, asi que retomar desde ese enlace
        no saltea nada.
        """
        url = enlace or self.url_delta_inicial(desde)
        nuevos: list[dict] = []
        while True:
            respuesta = self._get(url, Prefer=f"odata.maxpagesize={TAMANO_DE_PAGINA}")
            if respuesta.status_code == 410 or "syncstate" in _codigo_de_error(respuesta).lower():
                raise _DeltaVencido()
            if respuesta.status_code != 200:
                raise GraphError(f"Graph respondio {respuesta.status_code} a la consulta delta.")
            datos = respuesta.json()
            for item in datos.get("value", ()):
                # Las bajas y los cambios de un mensaje que se borro llegan con
                # "@removed": no hay nada que ingerir. Los borradores no son
                # correo recibido.
                if "@removed" in item or item.get("isDraft") or not item.get("id"):
                    continue
                nuevos.append(item)
            if datos.get("@odata.deltaLink"):
                return nuevos, datos["@odata.deltaLink"]
            siguiente = datos.get("@odata.nextLink")
            if not siguiente:
                # Graph siempre cierra con deltaLink; si no, no hay corte valido.
                return nuevos, None
            if limit is not None and len(nuevos) >= limit:
                return nuevos, siguiente
            url = siguiente

    def descargar(self, item: dict) -> NormalizedEmail:
        """Baja el MIME completo y lo normaliza con el mismo componente que Gmail."""
        respuesta = self._get(f"{GRAPH}/me/messages/{quote(item['id'], safe='')}/$value")
        if respuesta.status_code != 200:
            raise GraphError(f"Graph respondio {respuesta.status_code} al pedir el mensaje.")
        return normalize_raw_bytes(
            respuesta.content,
            tenant_id=self.tenant_id,
            mailbox=self.address,
            source=PROVIDER,
            received_at=_a_hora_local(item.get("receivedDateTime")),
            thread_id=item.get("conversationId"),
        )

    def fetch(
        self,
        tenant_id: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> list[NormalizedEmail]:
        """``EmailSource``: correos desde ``since``, del mas antiguo al mas reciente."""
        del tenant_id
        desde = since or datetime.now() - timedelta(days=self._settings.ms_backfill_days)
        items, _ = self.cambios(None, desde, limit)
        return self._normalizar(items[:limit] if limit else items)

    def _normalizar(self, items: list[dict]) -> list[NormalizedEmail]:
        correos: list[NormalizedEmail] = []
        for item in items:
            try:
                correos.append(self.descargar(item))
            except GraphThrottled:
                raise
            except Exception:
                logger.exception("no se pudo normalizar un mensaje de Graph")
        correos.sort(key=lambda e: e.sent_at)
        return correos


# --------------------------------------------------------------------------- #
# Sincronizacion
# --------------------------------------------------------------------------- #


def _anotar_error(tenant_id: str, mensaje: str, estado_nuevo: str | None) -> None:
    with session_scope() as session:
        estado = _estado(TenantScope(session, tenant_id))
        if estado is None:
            return
        if estado_nuevo:
            estado.status = estado_nuevo
        estado.last_error = mensaje


def sync(
    tenant_id: str,
    limit: int | None = None,
    full: bool = False,
    settings: Settings | None = None,
) -> dict:
    """Ingiere el correo nuevo de la casilla y lo evalua. Resumen de la corrida.

    En dos tiempos, a diferencia de Gmail: primero se trae todo de Graph, sin
    transaccion abierta, y recien despues se ingiere y se avanza el corte en una
    sola transaccion. Asi un limite persistente de Microsoft corta la ronda sin
    haber ingerido la mitad ni movido el ``deltaLink``.
    """
    from antiphishing.pipeline import AnalysisPipeline

    settings = settings or get_settings()
    create_all()
    summary: dict = {"tenant": tenant_id, "proveedor": PROVIDER}

    credencial = load_credentials(settings, tenant_id)
    with session_scope() as session:
        estado = _estado(TenantScope(session, tenant_id))
        enlace = None if full or estado is None else estado.delta_link

    source = GraphSource(tenant_id, credencial, settings)
    desde = datetime.now() - timedelta(days=settings.ms_backfill_days)
    incremental = bool(enlace)
    try:
        address = source.address
        try:
            items, corte = source.cambios(enlace, desde, limit)
        except _DeltaVencido:
            logger.info("el deltaLink de Outlook vencio para %s: se rehace por fecha", tenant_id)
            incremental = False
            items, corte = source.cambios(None, desde, limit)
        emails = source._normalizar(items)
    except GraphNotConfigured as exc:
        _anotar_error(tenant_id, _safe_error(exc), "error")
        raise
    except GraphThrottled as exc:
        # El conector sigue sano: no hay que reconectar nada, solo esperar.
        _anotar_error(tenant_id, _safe_error(exc), "conectado")
        summary["error"] = _safe_error(exc)
        return summary
    except Exception as exc:
        _anotar_error(tenant_id, _safe_error(exc), "error")
        logger.error("fallo la sincronizacion de Outlook: %s", type(exc).__name__)
        logger.debug("detalle del fallo de sincronizacion", exc_info=True)
        summary["error"] = _safe_error(exc)
        return summary

    with session_scope() as session:
        scope = TenantScope(session, tenant_id)
        estado = _estado(scope)
        if estado is None:
            estado = ConnectorState(provider=PROVIDER, status="conectado")
            scope.add(estado)
        estado.account = address

        try:
            if scope.first(scope.select(Mailbox).where(Mailbox.email == address)) is None:
                scope.add(
                    Mailbox(
                        email=address,
                        display_name=address.split("@")[0],
                        role="casilla conectada",
                    )
                )
                scope.flush()

            # Mismo criterio que gmail.sync: lo viejo del backfill y el correo
            # automatico (rebotes, avisos de entrega) alimentan el contexto pero
            # no se alertan. Desde la Bandeja de entrada no llega correo
            # saliente, asi que is_outbound no aplica.
            recent_cutoff = datetime.now() - timedelta(days=2)

            def _solo_contexto(e: NormalizedEmail) -> bool:
                return e.is_automated or e.received_at < recent_cutoff

            history = [e for e in emails if _solo_contexto(e)]
            current = [e for e in emails if not _solo_contexto(e)]

            pipeline = AnalysisPipeline(scope)
            if history:
                pipeline.ingest(history, is_history=True, score=False)
            _, scored = pipeline.ingest(current, is_history=False, score=True)

            # El corte avanza recien ahora, con lo ingerido en la misma
            # transaccion. Un corte None (Graph no cerro la ronda) no pisa el
            # anterior.
            if corte:
                estado.delta_link = corte
            estado.messages_ingested = (estado.messages_ingested or 0) + len(emails)
            estado.last_sync_at = datetime.now()
            estado.status = "conectado"
            estado.last_error = ""

            summary.update(
                modo="incremental" if incremental else "completo",
                traidos=len(emails),
                historial=len(history),
                automaticos=sum(1 for e in emails if e.is_automated),
                puntuados=scored,
                casilla=address,
            )
        except Exception as exc:  # pragma: no cover - depende de la base
            session.rollback()
            estado = _estado(scope)
            if estado is not None:
                estado.status = "error"
                estado.last_error = _safe_error(exc)
            logger.error("fallo la ingesta de Outlook: %s", type(exc).__name__)
            logger.debug("detalle del fallo de ingesta", exc_info=True)
            summary["error"] = _safe_error(exc)

    return summary


def _first_tenant() -> str:
    from sqlalchemy import select

    create_all()
    with session_scope() as session:
        tenant_id = session.execute(select(Tenant.id).order_by(Tenant.id)).scalars().first()
    if tenant_id is None:
        raise GraphNotConfigured("No hay tenants cargados. Correr 'make seed'.")
    return tenant_id


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    parser = argparse.ArgumentParser(description="Conector de Outlook (Microsoft Graph)")
    parser.add_argument("command", choices=("sync", "status"))
    parser.add_argument("--tenant", help="Tenant (por defecto, el primero)")
    parser.add_argument("--limit", type=int, default=None, help="Maximo de correos")
    parser.add_argument(
        "--full", action="store_true", help="Ignora el deltaLink y rehace por fecha"
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    try:
        tenant_id = args.tenant or _first_tenant()

        if args.command == "sync":
            summary = sync(tenant_id, limit=args.limit, full=args.full, settings=settings)
            print("\nSincronizacion de Outlook")
            for key, value in summary.items():
                print(f"  {key:<24} {value}")
            print()
            return 1 if summary.get("error") else 0

        create_all()
        with session_scope() as session:
            estado = _estado(TenantScope(session, tenant_id))
            print(f"\nConector Outlook — tenant {tenant_id}")
            if estado is None or not estado.token_blob:
                # La autorizacion es solo web: la app de Entra ID es un cliente
                # confidencial con URI de redireccion registrada.
                print("  estado: sin autorizar. Conectar desde Ajustes en el panel.\n")
                return 0
            print(f"  estado              {estado.status}")
            print(f"  casilla             {estado.account or '—'}")
            print(f"  ultima sincro       {estado.last_sync_at or '—'}")
            print(f"  correos ingeridos   {estado.messages_ingested}")
            print(f"  corte delta         {'guardado' if estado.delta_link else '—'}")
            if estado.last_error:
                print(f"  ultimo error        {estado.last_error}")
            print()
        return 0

    except GraphNotConfigured as exc:
        print(f"\n{exc}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
