"""Conector con Gmail via la API oficial de Google Workspace.

Cubre el objetivo especifico (i) del informe: "conectores nativos con proveedores
de correo, comenzando por Gmail a traves de su API oficial".

    make setup-gmail
    make gmail-auth     # flujo OAuth, una sola vez por casilla
    make gmail-sync     # ingesta incremental

**Postura de seguridad, y es deliberada.** El alcance por defecto es
``gmail.readonly``: el conector lee y no puede modificar nada, ni siquiera si el
codigo se lo pidiera. Escribir etiquetas sobre la casilla real -que es lo que la
Seccion 3.3 describe como senalizacion visual sobre el correo- exige dos cosas a
la vez: poner ``AP_GMAIL_ENABLE_LABELS=true`` y volver a autorizar con el alcance
``gmail.modify``. Son dos pasos y no uno porque el resultado es una escritura en
el buzon real de una persona, y eso no debe poder ocurrir por accidente ni por un
valor de configuracion olvidado.

**El token se guarda cifrado** con la clave derivada del tenant, en la misma
boveda que protege los mapas de PII. Un token de Gmail da acceso de lectura a todo
el correo de una casilla: dejarlo en claro en el disco seria peor que cualquier
cosa que la plataforma pretenda evitar.

**Sincronizacion incremental por ``historyId``.** El backfill inicial trae los
ultimos N dias para poblar los perfiles conductuales y el grafo -sin ese historial
las capas 1, 2 y 4 no tienen contra que comparar-, y a partir de ahi solo se piden
los cambios. Volver a listar el buzon entero en cada corrida gastaria la cuota de
la API sin ninguna ganancia.
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import sys
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from antiphishing.config import Settings, get_settings
from antiphishing.db import create_all, session_scope
from antiphishing.ingest.base import NormalizedEmail
from antiphishing.models_db import ConnectorState, Mailbox, Tenant
from antiphishing.persistence import make_vault
from antiphishing.preprocess.mime import normalize_raw_bytes
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)

PROVIDER = "gmail"

SCOPE_READONLY = "https://www.googleapis.com/auth/gmail.readonly"
SCOPE_MODIFY = "https://www.googleapis.com/auth/gmail.modify"

# Etiquetas que la plataforma crea en la casilla cuando se habilita la escritura.
LABEL_PREFIX = "Antiphishing"
LABEL_BY_LEVEL = {
    "sospechoso": f"{LABEL_PREFIX}/Sospechoso",
    "riesgoso": f"{LABEL_PREFIX}/Riesgoso",
    "critico": f"{LABEL_PREFIX}/Critico",
}

_MISSING_DEPS = (
    "Faltan las librerias de Google. Instalarlas con:\n"
    "    make setup-gmail\n"
    "(equivale a: uv sync --extra gmail)"
)


class GmailNotConfigured(RuntimeError):
    """Falta el archivo de credenciales o la autorizacion del usuario."""


# Errores cuyo mensaje es seguro mostrar: los definimos nosotros y no arrastran
# datos del correo.
_SAFE_ERROR_TYPES = (GmailNotConfigured, PermissionError, ValueError, LookupError)


def _safe_error(exc: BaseException, limit: int = 200) -> str:
    """Descripcion del error apta para persistir y para servir por la API.

    De los errores propios se conserva el mensaje, porque es informativo y no
    contiene datos del correo. De cualquier otro se guarda solo el tipo: el texto
    de una excepcion de base de datos o de red puede incluir la sentencia SQL con
    sus parametros, o la URL con credenciales.
    """
    if isinstance(exc, _SAFE_ERROR_TYPES):
        return str(exc)[:limit]
    return (
        f"{type(exc).__name__} (detalle omitido: puede contener datos del correo; "
        f"ver el log de depuracion)"
    )


def required_scopes(settings: Settings) -> list[str]:
    """Alcances a solicitar. Solo lectura salvo habilitacion explicita."""
    return [SCOPE_MODIFY] if settings.gmail_enable_labels else [SCOPE_READONLY]


def _token_path(settings: Settings, tenant_id: str) -> Path:
    directory = settings.resolve(settings.gmail_token_dir)
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{tenant_id}.token.enc"


def _leer_blob(settings: Settings, tenant_id: str) -> bytes | None:
    """Blob cifrado del token, de la base o -por compatibilidad- del disco.

    El token vive en ``ConnectorState.token_blob``. Antes vivia en un archivo
    bajo ``data/gmail_tokens/``, y ese camino se conserva como respaldo con
    **migracion perezosa**: si aparece el archivo, se pasa a la base y se borra.
    Nadie tiene que correr nada para migrar.

    El motivo de mudarlo no es prolijidad: ``DELETE /api/tenant`` recorre
    ``TENANT_SCOPED_TABLES``, asi que un token en la base se borra junto con la
    empresa. El archivo quedaba huerfano en el disco, que es exactamente lo que
    una politica de conservacion no puede permitir.
    """
    with session_scope() as session:
        scope = TenantScope(session, tenant_id)
        state = scope.first(scope.select(ConnectorState).where(ConnectorState.provider == PROVIDER))
        if state is not None and state.token_blob:
            return bytes(state.token_blob)

    path = _token_path(settings, tenant_id)
    if not path.exists():
        return None

    blob = path.read_bytes()
    _guardar_blob(tenant_id, blob)
    path.unlink(missing_ok=True)
    logger.info("token de Gmail migrado del disco a la base para %s", tenant_id)
    return blob


def _guardar_blob(tenant_id: str, blob: bytes, session=None) -> None:
    """Persiste el blob cifrado en ``ConnectorState.token_blob``.

    Con ``session`` escribe en esa transaccion -asi el callback guarda el token
    y el estado del conector de forma atomica-; sin ella abre la suya, que es el
    camino del CLI.
    """

    def _escribir(sesion) -> None:
        scope = TenantScope(sesion, tenant_id)
        state = scope.first(scope.select(ConnectorState).where(ConnectorState.provider == PROVIDER))
        if state is None:
            state = ConnectorState(provider=PROVIDER, status="conectado")
            scope.add(state)
        state.token_blob = blob

    if session is not None:
        _escribir(session)
        return
    with session_scope() as propia:
        _escribir(propia)


def _load_credentials(settings: Settings, tenant_id: str):
    """Carga el token cifrado del tenant y lo refresca si hace falta."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:  # pragma: no cover - depende del entorno
        raise GmailNotConfigured(_MISSING_DEPS) from exc

    blob = _leer_blob(settings, tenant_id)
    if blob is None:
        raise GmailNotConfigured(
            f"El tenant {tenant_id} no tiene autorizacion de Gmail.\n"
            "Conectar desde Ajustes, o ejecutar: make gmail-auth"
        )

    vault = make_vault(tenant_id)
    payload = vault.unseal(blob)
    credentials = Credentials.from_authorized_user_info(
        json.loads(payload["token"]), required_scopes(settings)
    )

    if not credentials.valid:
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            _store_credentials(settings, tenant_id, credentials)
        else:
            raise GmailNotConfigured(
                "La autorizacion de Gmail expiro: reconectar desde Ajustes "
                "(o ejecutar de nuevo make gmail-auth)."
            )
    return credentials


def _store_credentials(settings: Settings, tenant_id: str, credentials, session=None) -> None:
    """Guarda el token cifrado con la clave derivada del tenant."""
    vault = make_vault(tenant_id)
    _guardar_blob(tenant_id, vault.seal({"token": credentials.to_json()}), session=session)
    logger.info("token de Gmail guardado cifrado en la base para %s", tenant_id)


def authorize(tenant_id: str, settings: Settings | None = None) -> str:
    """Corre el flujo OAuth de aplicacion instalada. Devuelve la casilla autorizada.

    Usa el flujo de loopback local: abre el navegador, el usuario aprueba y Google
    redirige a ``localhost``. Es el flujo apropiado para una aplicacion de
    escritorio y no requiere exponer un servidor publico.
    """
    settings = settings or get_settings()
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as exc:  # pragma: no cover
        raise GmailNotConfigured(_MISSING_DEPS) from exc

    credentials_path = settings.resolve(settings.gmail_credentials_path)
    if not credentials_path.exists():
        raise GmailNotConfigured(
            f"No se encontro {credentials_path}.\n\n"
            "Pasos en Google Cloud Console:\n"
            "  1. Crear un proyecto.\n"
            "  2. Habilitar la API de Gmail.\n"
            "  3. Configurar la pantalla de consentimiento (tipo Externo, en modo\n"
            "     Testing) y agregarse como usuario de prueba.\n"
            "  4. Crear credenciales de tipo 'ID de cliente de OAuth' para\n"
            "     'Aplicacion de escritorio'.\n"
            f"  5. Descargar el JSON y guardarlo como {credentials_path}.\n"
        )

    scopes = required_scopes(settings)
    if settings.gmail_enable_labels:
        print(
            "\nATENCION: AP_GMAIL_ENABLE_LABELS esta en true, asi que se pedira el\n"
            "alcance gmail.modify y la plataforma podra ESCRIBIR etiquetas en la\n"
            "casilla real. Para solo lectura, poner esa variable en false.\n"
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), scopes)
    credentials = flow.run_local_server(port=0, prompt="consent")

    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    address = profile.get("emailAddress", "")

    _store_credentials(settings, tenant_id, credentials)

    create_all()
    with session_scope() as session:
        if session.get(Tenant, tenant_id) is None:
            raise GmailNotConfigured(
                f"El tenant {tenant_id} no existe en la base. Correr 'make seed' "
                "o crear el tenant antes de autorizar."
            )
        scope = TenantScope(session, tenant_id)
        state = scope.first(scope.select(ConnectorState).where(ConnectorState.provider == PROVIDER))
        if state is None:
            state = ConnectorState(provider=PROVIDER)
            scope.add(state)
        state.status = "conectado"
        state.account = address
        # Igual que en el callback web: guardar el historyId aca haria que la
        # primera sincronizacion fuera incremental y se saltara el backfill.
        state.history_id = None
        state.last_error = ""

    return address


class GmailSource:
    """Fuente de correo respaldada por la API de Gmail."""

    name = PROVIDER

    def __init__(
        self,
        tenant_id: str,
        settings: Settings | None = None,
        credentials=None,
    ) -> None:
        self._settings = settings or get_settings()
        self.tenant_id = tenant_id
        self._service = None
        self._address: str | None = None
        # Credenciales ya cargadas por el llamador. Importa quien las carga:
        # refrescar el token escribe en la base, y si eso pasara dentro de una
        # transaccion que ya tomo el candado de escritura de SQLite, la sesion
        # anidada esperaria a si misma hasta el busy_timeout. Ver sync().
        self._credentials = credentials

    @property
    def service(self):
        if self._service is None:
            try:
                from googleapiclient.discovery import build
            except ImportError as exc:  # pragma: no cover
                raise GmailNotConfigured(_MISSING_DEPS) from exc
            credentials = self._credentials or _load_credentials(self._settings, self.tenant_id)
            self._service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        return self._service

    @property
    def address(self) -> str:
        if self._address is None:
            profile = self.service.users().getProfile(userId="me").execute()
            self._address = profile.get("emailAddress", "")
        return self._address

    def profile_history_id(self) -> str | None:
        profile = self.service.users().getProfile(userId="me").execute()
        return str(profile.get("historyId") or "") or None

    # -- listado ---------------------------------------------------------- #

    def _list_ids(self, query: str, limit: int | None) -> Iterator[str]:
        page_token = None
        seen = 0
        while True:
            response = (
                self.service.users()
                .messages()
                .list(userId="me", q=query, pageToken=page_token, maxResults=100)
                .execute()
            )
            for item in response.get("messages", ()):
                yield item["id"]
                seen += 1
                if limit is not None and seen >= limit:
                    return
            page_token = response.get("nextPageToken")
            if not page_token:
                return

    def _changed_ids(self, history_id: str, limit: int | None) -> tuple[list[str], str | None]:
        """Ids agregados desde ``history_id``, y el nuevo punto de corte."""
        added: list[str] = []
        page_token = None
        latest = history_id

        while True:
            try:
                response = (
                    self.service.users()
                    .history()
                    .list(
                        userId="me",
                        startHistoryId=history_id,
                        historyTypes=["messageAdded"],
                        pageToken=page_token,
                    )
                    .execute()
                )
            except Exception as exc:  # pragma: no cover - depende de la API
                # Un historyId demasiado viejo lo invalida Google con un 404. En
                # ese caso hay que volver a listar por fecha, no fallar.
                logger.warning("historial invalido (%s): se rehace por fecha", exc)
                return [], None

            for record in response.get("history", ()):
                latest = str(record.get("id") or latest)
                for entry in record.get("messagesAdded", ()):
                    message = entry.get("message") or {}
                    if message.get("id"):
                        added.append(message["id"])
                        if limit is not None and len(added) >= limit:
                            return added, latest

            page_token = response.get("nextPageToken")
            if not page_token:
                break

        return added, response.get("historyId") or latest

    def _fetch_raw(self, message_id: str) -> tuple[bytes, str | None, datetime, bool]:
        """Trae un mensaje crudo, y si la casilla lo **envio** en lugar de recibirlo.

        La etiqueta ``SENT`` la pone Google y no se puede falsificar desde
        afuera, que es justo lo que la hace util: distingue el correo que la
        propia casilla mando -incluida una respuesta a un phishing, que cita su
        texto- de un correo externo que dice venir de una direccion interna, que
        es el vector del BEC y tiene que seguir puntuandose.
        """
        payload = (
            self.service.users().messages().get(userId="me", id=message_id, format="raw").execute()
        )
        raw = base64.urlsafe_b64decode(payload["raw"].encode("ascii"))
        thread_id = payload.get("threadId")
        internal = payload.get("internalDate")
        received = datetime.fromtimestamp(int(internal) / 1000.0) if internal else datetime.now()
        es_saliente = "SENT" in (payload.get("labelIds") or ())
        return raw, thread_id, received, es_saliente

    def fetch(
        self,
        tenant_id: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> Iterator[NormalizedEmail]:
        """Trae correos recibidos, del mas antiguo al mas reciente."""
        del tenant_id  # la fuente ya esta ligada a su tenant
        query_parts = ["in:inbox"]
        if since is not None:
            query_parts.append(f"after:{since.strftime('%Y/%m/%d')}")
        query = " ".join(query_parts)

        collected: list[NormalizedEmail] = []
        for message_id in self._list_ids(query, limit):
            try:
                raw, thread_id, received, es_saliente = self._fetch_raw(message_id)
                normalizado = normalize_raw_bytes(
                    raw,
                    tenant_id=self.tenant_id,
                    mailbox=self.address,
                    source=PROVIDER,
                    received_at=received,
                    thread_id=thread_id,
                )
                collected.append(replace(normalizado, is_outbound=es_saliente))
            except Exception:
                logger.exception("no se pudo normalizar el mensaje %s", message_id)

        collected.sort(key=lambda e: e.sent_at)
        yield from collected

    def fetch_incremental(
        self, history_id: str, limit: int | None = None
    ) -> tuple[list[NormalizedEmail], str | None]:
        """Trae solo lo agregado desde ``history_id``."""
        ids, latest = self._changed_ids(history_id, limit)
        emails: list[NormalizedEmail] = []
        for message_id in ids:
            try:
                raw, thread_id, received, es_saliente = self._fetch_raw(message_id)
                normalizado = normalize_raw_bytes(
                    raw,
                    tenant_id=self.tenant_id,
                    mailbox=self.address,
                    source=PROVIDER,
                    received_at=received,
                    thread_id=thread_id,
                )
                emails.append(replace(normalizado, is_outbound=es_saliente))
            except Exception:
                logger.exception("no se pudo normalizar el mensaje %s", message_id)
        emails.sort(key=lambda e: e.sent_at)
        return emails, latest

    # -- escritura de etiquetas ------------------------------------------- #

    def ensure_labels(self) -> dict[str, str]:
        """Crea las etiquetas de la plataforma si no existen. Requiere gmail.modify."""
        if not self._settings.gmail_enable_labels:
            raise PermissionError(
                "La escritura de etiquetas esta deshabilitada. Requiere "
                "AP_GMAIL_ENABLE_LABELS=true y reautorizar con alcance gmail.modify."
            )
        existing = {
            label["name"]: label["id"]
            for label in self.service.users().labels().list(userId="me").execute().get("labels", ())
        }
        result: dict[str, str] = {}
        for name in LABEL_BY_LEVEL.values():
            if name in existing:
                result[name] = existing[name]
                continue
            created = (
                self.service.users()
                .labels()
                .create(
                    userId="me",
                    body={
                        "name": name,
                        "labelListVisibility": "labelShow",
                        "messageListVisibility": "show",
                    },
                )
                .execute()
            )
            result[name] = created["id"]
            logger.info("etiqueta creada en la casilla: %s", name)
        return result

    def apply_label(self, gmail_message_id: str, level: str) -> bool:
        """Aplica la etiqueta del nivel de riesgo. **Escribe en la casilla real.**"""
        if not self._settings.gmail_enable_labels:
            return False
        name = LABEL_BY_LEVEL.get(level)
        if name is None:
            return False
        label_ids = self.ensure_labels()
        self.service.users().messages().modify(
            userId="me",
            id=gmail_message_id,
            body={"addLabelIds": [label_ids[name]]},
        ).execute()
        return True


def sync(
    tenant_id: str,
    limit: int | None = None,
    full: bool = False,
    settings: Settings | None = None,
) -> dict:
    """Ingiere correo real y lo evalua. Devuelve un resumen de la corrida."""
    from antiphishing.pipeline import AnalysisPipeline

    settings = settings or get_settings()
    create_all()

    # Las credenciales se cargan ANTES de abrir la transaccion: cargarlas puede
    # refrescar el token y escribirlo, y hacerlo dentro del session_scope de
    # abajo seria escribir desde una sesion anidada mientras la externa tiene el
    # candado de escritura de SQLite. Ver GmailSource.__init__.
    credentials = _load_credentials(settings, tenant_id)
    source = GmailSource(tenant_id, settings, credentials=credentials)
    summary: dict = {"tenant": tenant_id, "proveedor": PROVIDER}

    with session_scope() as session:
        scope = TenantScope(session, tenant_id)
        state = scope.first(scope.select(ConnectorState).where(ConnectorState.provider == PROVIDER))
        if state is None:
            state = ConnectorState(provider=PROVIDER, status="conectado")
            scope.add(state)

        try:
            address = source.address
            state.account = address

            # La casilla real se registra como casilla del tenant, para que la
            # bandeja y el grafo la reconozcan como interna.
            existing = scope.first(scope.select(Mailbox).where(Mailbox.email == address.lower()))
            if existing is None:
                scope.add(
                    Mailbox(
                        email=address.lower(),
                        display_name=address.split("@")[0],
                        role="casilla conectada",
                    )
                )
                scope.flush()

            incremental = bool(state.history_id) and not full
            if incremental:
                emails, latest = source.fetch_incremental(state.history_id, limit)
                if latest is None:
                    # El punto de corte quedo invalido: se rehace por fecha.
                    incremental = False
                else:
                    state.history_id = latest

            if not incremental:
                since = datetime.now() - timedelta(days=settings.gmail_backfill_days)
                emails = list(source.fetch(since=since, limit=limit))
                state.history_id = source.profile_history_id()

            summary["modo"] = "incremental" if incremental else "completo"
            summary["traidos"] = len(emails)

            pipeline = AnalysisPipeline(scope)
            # El backfill inicial se ingiere como historial: alimenta los perfiles
            # y el grafo, pero no tiene sentido alertar sobre correo de hace meses.
            # Solo los ultimos dos dias se puntuan.
            recent_cutoff = datetime.now() - timedelta(days=2)

            # El correo que la casilla envio va a historial aunque sea reciente:
            # alimenta el grafo -a quien le escribe la empresa, si la relacion es
            # reciproca- pero no es una amenaza entrante. Sin esto, responder un
            # phishing hacia la propia casilla generaba una alerta critica sobre
            # la respuesta, porque cita el texto del ataque y la capa 2 no
            # reconocia a la casilla propia escribiendose a si misma.
            # A historial va lo que no corresponde alertar: lo viejo, lo que la
            # propia casilla envio, y el correo automatico de sistema (rebotes y
            # avisos de entrega). Los tres alimentan el contexto -grafo, perfiles-
            # pero ninguno es una amenaza entrante sobre la que valga avisar.
            def _solo_contexto(e) -> bool:
                return e.is_outbound or e.is_automated or e.received_at < recent_cutoff

            history = [e for e in emails if _solo_contexto(e)]
            current = [e for e in emails if not _solo_contexto(e)]

            if history:
                pipeline.ingest(history, is_history=True, score=False)
            stored, scored = pipeline.ingest(current, is_history=False, score=True)

            state.messages_ingested = (state.messages_ingested or 0) + len(emails)
            state.last_sync_at = datetime.now()
            state.status = "conectado"
            state.last_error = ""

            summary["historial"] = len(history)
            summary["salientes"] = sum(1 for e in emails if e.is_outbound)
            summary["automaticos"] = sum(1 for e in emails if e.is_automated)
            summary["puntuados"] = scored
            summary["casilla"] = address
            summary["escritura_de_etiquetas"] = settings.gmail_enable_labels

        except GmailNotConfigured:
            raise
        except Exception as exc:  # pragma: no cover - depende de la API
            # Se guarda el TIPO de error, nunca su mensaje completo.
            #
            # Un fallo de SQLAlchemy sobre el INSERT arrastra en su texto la
            # sentencia y sus parametros, es decir el asunto y el cuerpo del correo
            # sin anonimizar. Y ``last_error`` se sirve al frontend por
            # GET /api/connectors, con lo cual seria PII persistida y expuesta por
            # la API. El detalle completo va al log de depuracion, que no se
            # publica.
            state.status = "error"
            state.last_error = _safe_error(exc)
            logger.error("fallo la sincronizacion de Gmail: %s", type(exc).__name__)
            logger.debug("detalle del fallo de sincronizacion", exc_info=True)
            summary["error"] = _safe_error(exc)

    return summary


def _first_tenant() -> str:
    from sqlalchemy import select

    create_all()
    with session_scope() as session:
        tenant_id = session.execute(select(Tenant.id).order_by(Tenant.id)).scalars().first()
    if tenant_id is None:
        raise GmailNotConfigured("No hay tenants cargados. Correr 'make seed'.")
    return tenant_id


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    parser = argparse.ArgumentParser(description="Conector de Gmail")
    parser.add_argument("command", choices=("auth", "sync", "status"))
    parser.add_argument("--tenant", help="Tenant (por defecto, el primero)")
    parser.add_argument("--limit", type=int, default=None, help="Maximo de correos")
    parser.add_argument("--full", action="store_true", help="Fuerza el backfill completo por fecha")
    args = parser.parse_args(argv)

    settings = get_settings()

    try:
        tenant_id = args.tenant or _first_tenant()

        if args.command == "auth":
            print(f"\nAutorizando Gmail para el tenant {tenant_id}")
            print(f"alcance solicitado: {', '.join(required_scopes(settings))}")
            address = authorize(tenant_id, settings)
            print(f"\nListo. Casilla autorizada: {address}")
            print("El token quedo cifrado con la clave derivada del tenant.")
            print("\nSiguiente paso: make gmail-sync\n")
            return 0

        if args.command == "sync":
            summary = sync(tenant_id, limit=args.limit, full=args.full, settings=settings)
            print("\nSincronizacion de Gmail")
            for key, value in summary.items():
                print(f"  {key:<24} {value}")
            print()
            return 1 if summary.get("error") else 0

        # status
        create_all()
        with session_scope() as session:
            scope = TenantScope(session, tenant_id)
            state = scope.first(
                scope.select(ConnectorState).where(ConnectorState.provider == PROVIDER)
            )
            print(f"\nConector Gmail — tenant {tenant_id}")
            if state is None:
                print(
                    "  estado: sin autorizar. Conectar desde Ajustes en el panel,\n"
                    "          o por terminal con 'make gmail-auth'.\n"
                )
                return 0
            print(f"  estado              {state.status}")
            print(f"  casilla             {state.account or '—'}")
            print(f"  ultima sincro       {state.last_sync_at or '—'}")
            print(f"  correos ingeridos   {state.messages_ingested}")
            print(f"  escribe etiquetas   {settings.gmail_enable_labels}")
            if state.last_error:
                print(f"  ultimo error        {state.last_error}")
            print()
        return 0

    except GmailNotConfigured as exc:
        print(f"\n{exc}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
