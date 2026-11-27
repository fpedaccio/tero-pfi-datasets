"""Flujo OAuth de Gmail para aplicacion web: el que dispara el boton del panel.

Es el complemento de ``gmail.py``, que implementa el flujo de aplicacion de
escritorio (``make gmail-auth``: abre un navegador en la maquina del operador y
espera en un puerto de loopback). Ese flujo sirve para el equipo de desarrollo,
pero no para una PyME: pide terminal, y una PyME que se da de alta desde el panel
no tiene por que abrir una.

Google trata los dos casos como **tipos de cliente distintos**, asi que el flujo
web necesita su propia credencial (``AP_GMAIL_WEB_CREDENTIALS_PATH``, tipo
"Aplicacion web") con la URI de redireccion registrada. Los tokens que emiten uno
u otro son intercambiables -``Credentials.to_json()`` embebe el ``client_id`` y
el ``client_secret`` que los emitio, y el refresh usa esos valores-, asi que
ambos caminos escriben en el mismo lugar y ``sync()`` no distingue de donde vino
la autorizacion.

Las cuatro funciones de este modulo son la **costura de testeo**: encapsulan todo
lo que habla con Google, con los imports adentro (igual que ``gmail.py``), asi
los tests del router las reemplazan sin instalar las librerias ni salir a la red.
"""

from __future__ import annotations

import logging

from antiphishing.config import Settings
from antiphishing.ingest.gmail import GmailNotConfigured, required_scopes

logger = logging.getLogger(__name__)

_MISSING_WEB_CREDENTIALS = (
    "No se encontro {path}.\n\n"
    "Pasos en Google Cloud Console:\n"
    "  1. Crear un proyecto y habilitar la API de Gmail.\n"
    "  2. Configurar la pantalla de consentimiento (Externo, en modo Testing) y\n"
    "     agregar como usuario de prueba la casilla que se va a conectar.\n"
    "  3. Crear credenciales 'ID de cliente de OAuth' para **Aplicacion web**.\n"
    "  4. Registrar como URI de redireccion autorizada, exactamente:\n"
    "     {redirect_uri}\n"
    "  5. Descargar el JSON y guardarlo como {path}.\n"
)


def _flow(settings: Settings, state: str | None = None):
    """Arma el ``Flow`` de google-auth-oauthlib para el cliente web."""
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError as exc:  # pragma: no cover - depende del entorno
        from antiphishing.ingest.gmail import _MISSING_DEPS

        raise GmailNotConfigured(_MISSING_DEPS) from exc

    path = settings.resolve(settings.gmail_web_credentials_path)
    if not path.exists():
        raise GmailNotConfigured(
            _MISSING_WEB_CREDENTIALS.format(path=path, redirect_uri=settings.gmail_redirect_uri)
        )

    return Flow.from_client_secrets_file(
        str(path),
        scopes=required_scopes(settings),
        redirect_uri=settings.gmail_redirect_uri,
        state=state,
    )


def build_authorization_url(
    settings: Settings, state: str, account: str = ""
) -> tuple[str, str | None]:
    """URL de consentimiento de Google, y el ``code_verifier`` de PKCE que le toca.

    Devuelve los dos porque **hay que guardar el verifier**: la libreria de
    Google activa PKCE por defecto y lo genera al armar esta URL, guardandolo en
    la instancia del ``Flow``. El canje del codigo ocurre en otro request, con
    otro ``Flow``, asi que si el verifier no se persiste se pierde y Google
    rechaza el canje con ``invalid_grant: Missing code verifier``.

    ``access_type=offline`` y ``prompt=consent`` no son opcionales: sin ellos
    Google puede devolver solo un token de acceso -sin refresh token- en una
    reautorizacion, y la sincronizacion dejaria de funcionar en una hora sin que
    nada lo explique.
    """
    flow = _flow(settings, state=state)
    kwargs = {
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    if account:
        # Le sugiere a Google con que cuenta iniciar, para que quien tiene varias
        # sesiones abiertas no autorice la equivocada.
        kwargs["login_hint"] = account
    # No se pide `include_granted_scopes`: la plataforma usa un solo alcance y,
    # con autorizacion incremental, Google puede devolver un superconjunto de
    # alcances que hace fallar el canje con "Scope has changed".
    url, _ = flow.authorization_url(**kwargs)
    return url, getattr(flow, "code_verifier", None)


def exchange_code(
    settings: Settings,
    code: str,
    state: str | None = None,
    code_verifier: str | None = None,
):
    """Canjea el ``code`` del callback por credenciales con refresh token.

    ``code_verifier`` es el que devolvio ``build_authorization_url`` y que quedo
    guardado con el ``state``. Sin el, Google rechaza el canje: recibio el
    ``code_challenge`` al autorizar y exige el verifier que lo genero.
    """
    flow = _flow(settings, state=state)
    if code_verifier:
        flow.code_verifier = code_verifier
    flow.fetch_token(code=code)
    return flow.credentials


def fetch_profile(credentials) -> tuple[str, str | None]:
    """Casilla autorizada y su ``historyId``, para arrancar el incremental."""
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:  # pragma: no cover
        from antiphishing.ingest.gmail import _MISSING_DEPS

        raise GmailNotConfigured(_MISSING_DEPS) from exc

    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    return profile.get("emailAddress", ""), str(profile.get("historyId") or "") or None


def revoke_token(credentials) -> bool:
    """Revoca el token en Google. Best-effort: un fallo no aborta la desconexion.

    Revocar del lado de Google es lo correcto -deja de existir el permiso, no
    solo nuestra copia-, pero si la red falla igual hay que borrar el token
    local: dejarlo por no haber podido avisarle a Google seria lo peor de los
    dos mundos.
    """
    token = getattr(credentials, "refresh_token", None) or getattr(credentials, "token", None)
    if not token:
        return False
    try:
        import requests

        respuesta = requests.post(
            "https://oauth2.googleapis.com/revoke",
            data={"token": token},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=5,
        )
        return respuesta.status_code == 200
    except Exception as exc:  # pragma: no cover - depende de la red
        logger.warning("no se pudo revocar el token en Google: %s", type(exc).__name__)
        return False
