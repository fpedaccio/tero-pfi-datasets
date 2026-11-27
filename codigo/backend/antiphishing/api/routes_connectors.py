"""Conectores de correo: autorizacion, sincronizacion y baja, desde el panel.

Hasta esta entrega conectar Gmail exigia una terminal: ``make gmail-auth`` corre
el flujo de aplicacion de escritorio, que abre un navegador local y espera en un
puerto de loopback. Sirve para el equipo; no sirve para una PyME que se da de
alta sola desde el panel. Este modulo mueve el flujo al navegador del cliente:
un boton, la pantalla de consentimiento de Google, y de vuelta a la pantalla de
donde salio.

Dos detalles que explican la forma del codigo.

**El callback llega sin sesion.** Es una navegacion que viene de
accounts.google.com: no trae el Bearer del panel ni puede traerlo. La identidad
sale de la fila ``OAuthState`` que se creo al arrancar el flujo, que ademas es de
un solo uso (defensa contra replay) y sabe a que pantalla volver. Por eso el
callback es el unico endpoint del modulo sin rol exigido: su credencial es el
``state``.

**El sync no puede correr dentro del request.** Un backfill de noventa dias
tarda minutos. Se encola en ``BackgroundTasks`` -que ejecuta funciones sincronas
en el threadpool, sin infraestructura nueva- y el panel sigue el avance por el
``status`` del conector. Un candado por tenant evita que dos sincronizaciones de
la misma empresa se pisen.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import RedirectResponse

from antiphishing.api.deps import get_config, get_scope, requiere_rol
from antiphishing.api.schemas import (
    ConnectorDeclareIn,
    GmailAuthStartIn,
    GmailAuthStartOut,
    GmailSyncIn,
    GmailSyncOut,
)
from antiphishing.config import Settings, get_settings
from antiphishing.db import get_db, session_scope
from antiphishing.ingest import gmail as gmail_cli
from antiphishing.ingest import gmail_web, graph
from antiphishing.models_db import AuditLog, ConnectorState, Mailbox, OAuthState, User
from antiphishing.seguridad import generar_token
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)

router = APIRouter(tags=["conectores"])

PROVEEDORES = ("gmail", "outlook", "synthetic")
VIDA_DEL_STATE = timedelta(minutes=10)

# Candados de sincronizacion, uno por tenant. Viven en el proceso porque el
# prototipo corre en uno solo; con varios trabajadores esto seria un candado en
# la base. La adquisicion es no bloqueante: si ya hay un sync en curso, la
# respuesta es un 409 y no una espera indefinida.
_candados: dict[str, threading.Lock] = {}
_candado_maestro = threading.Lock()


def _candado_de(tenant_id: str) -> threading.Lock:
    with _candado_maestro:
        return _candados.setdefault(tenant_id, threading.Lock())


def _sync_en_segundo_plano(
    tenant_id: str, limit: int | None, full: bool, proveedor: str = "gmail"
) -> None:
    """Corre el ``sync`` del proveedor y libera el candado, pase lo que pase.

    El candado es el mismo para Gmail y Outlook: dos sincronizaciones de la
    misma empresa no se solapan aunque sean de proveedores distintos, porque
    las dos escriben en los mismos perfiles y el mismo grafo.

    No toca el estado del conector ante un error: cada ``sync()`` ya persiste su
    propio ``last_error`` sanitizado (nunca el cuerpo del correo).
    """
    candado = _candado_de(tenant_id)
    try:
        if proveedor == graph.PROVIDER:
            resumen = graph.sync(tenant_id, limit=limit, full=full)
        else:
            resumen = gmail_cli.sync(tenant_id, limit=limit, full=full)
        logger.info(
            "sincronizacion de %s para %s: %s", proveedor, tenant_id, resumen.get("modo", "?")
        )
    except graph.GraphNotConfigured:
        # graph.sync() ya dejo el conector en error con el motivo.
        logger.info("sincronizacion de Outlook sin autorizacion valida para %s", tenant_id)
    except gmail_cli.GmailNotConfigured as exc:
        with session_scope() as session:
            estado = _estado_de(TenantScope(session, tenant_id), "gmail")
            if estado is not None:
                estado.status = "error"
                estado.last_error = gmail_cli._safe_error(exc)
    except Exception:  # pragma: no cover - depende de la API del proveedor
        logger.exception("fallo la sincronizacion de %s para %s", proveedor, tenant_id)
    finally:
        if candado.locked():
            candado.release()


def _estado_de(scope: TenantScope, proveedor: str) -> ConnectorState | None:
    return scope.first(scope.select(ConnectorState).where(ConnectorState.provider == proveedor))


def _estado_de_gmail(scope: TenantScope) -> ConnectorState | None:
    return _estado_de(scope, "gmail")


# --------------------------------------------------------------------------- #
# Autorizacion
# --------------------------------------------------------------------------- #


@router.post("/connectors/gmail/authorize/start", response_model=GmailAuthStartOut)
def iniciar_autorizacion(
    payload: GmailAuthStartIn,
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> GmailAuthStartOut:
    """Devuelve la URL de consentimiento de Google a la que ir.

    El ``state`` que viaja en esa URL es un token opaco de un solo uso, atado a
    este tenant y a este usuario: es lo que le permite al callback saber quien
    autorizo sin tener una sesion.
    """
    state, _ = generar_token()
    fila = OAuthState(
        state=state,
        provider="gmail",
        initiated_by=usuario.email,
        return_to=payload.return_to,
        account=payload.account.strip().lower(),
        expires_at=datetime.now() + VIDA_DEL_STATE,
    )
    scope.add(fila)

    try:
        url, code_verifier = gmail_web.build_authorization_url(
            settings, state, payload.account.strip().lower()
        )
        # El verifier de PKCE tiene que sobrevivir hasta el callback, que es otro
        # request: si no, Google rechaza el canje con "Missing code verifier".
        fila.code_verifier = code_verifier
    except gmail_cli.GmailNotConfigured as exc:
        # 409 y no 500: no es un error de la plataforma, es configuracion que
        # falta, y el mensaje dice exactamente que hacer en Google Cloud.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:oauth-iniciado",
            target="gmail",
            detail={"casilla": payload.account.strip().lower()},
        )
    )
    scope.session.commit()
    return GmailAuthStartOut(authorization_url=url, expires_in=int(VIDA_DEL_STATE.total_seconds()))


@router.get("/connectors/gmail/callback", include_in_schema=False)
def callback_de_gmail(
    state: str = "",
    code: str = "",
    error: str = "",
    session=Depends(get_db),
    settings: Settings = Depends(get_config),
) -> RedirectResponse:
    """Recibe la respuesta de Google y deja el conector autorizado.

    Responde siempre con una redireccion y nunca con JSON: del otro lado hay una
    persona a mitad de un flujo, no un cliente de API. El resultado viaja como
    query param (``?gmail=ok`` / ``?gmail=error&motivo=...``) para que la
    pantalla lo cuente.
    """
    base = settings.frontend_url.rstrip("/")

    def _volver(destino: str, **params: str) -> RedirectResponse:
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return RedirectResponse(url=f"{base}/{destino}?{query}", status_code=302)

    fila = None
    if state:
        fila = session.query(OAuthState).filter(OAuthState.state == state).one_or_none()

    if fila is None or fila.used or fila.provider != "gmail" or fila.expires_at <= datetime.now():
        # Un state desconocido, vencido, ya usado o de otro proveedor no dice
        # cual de esas cosas fue: no hay razon para ayudar a distinguirlas.
        return _volver("ajustes", gmail="error", motivo="estado_invalido")

    destino = fila.return_to or "ajustes"
    fila.used = True
    session.commit()

    if error or not code:
        return _volver(destino, gmail="error", motivo="acceso_denegado")

    scope = TenantScope(session, fila.tenant_id)
    try:
        credenciales = gmail_web.exchange_code(
            settings, code, state=state, code_verifier=fila.code_verifier
        )
        casilla, history_id = gmail_web.fetch_profile(credenciales)
    except gmail_cli.GmailNotConfigured:
        return _volver(destino, gmail="error", motivo="configuracion_incompleta")
    except Exception:  # pragma: no cover - depende de Google
        logger.exception("fallo el canje del codigo de OAuth de Gmail")
        return _volver(destino, gmail="error", motivo="canje_fallido")

    # Token, estado del conector y casilla, en una sola transaccion: no puede
    # quedar un token guardado con un estado que diga "desconectado".
    estado = _estado_de_gmail(scope)
    if estado is None:
        estado = ConnectorState(provider="gmail")
        scope.add(estado)
    gmail_cli._store_credentials(settings, fila.tenant_id, credenciales, session=session)
    estado.status = "conectado"
    estado.account = casilla.lower()
    # NO se guarda el historyId del perfil. `sync()` lo interpreta como "ya hay
    # un punto de corte" y arranca en modo incremental, con lo cual la primera
    # corrida solo miraria los cambios posteriores a la autorizacion -o sea,
    # nada- y el backfill de 90 dias que alimenta los perfiles y el grafo no
    # ocurriria nunca. Dejarlo en None es lo que hace que la primera
    # sincronizacion traiga el historial; sync() escribe el corte al terminar.
    estado.history_id = None
    estado.last_error = ""

    # La casilla conectada se vigila como propia: si no, la bandeja mostraria
    # correos de una casilla que el motor considera externa.
    if scope.first(scope.select(Mailbox).where(Mailbox.email == casilla.lower())) is None:
        scope.add(
            Mailbox(
                email=casilla.lower(),
                display_name=casilla.split("@")[0],
                role="casilla conectada",
            )
        )

    scope.add(
        AuditLog(
            actor=fila.initiated_by or "sistema",
            action="conector:autorizado",
            target="gmail",
            detail={"casilla": casilla.lower(), "escribe_etiquetas": settings.gmail_enable_labels},
        )
    )
    session.commit()

    return _volver(destino, gmail="ok", cuenta=casilla.lower())


# --------------------------------------------------------------------------- #
# Sincronizacion y baja
# --------------------------------------------------------------------------- #


@router.post(
    "/connectors/gmail/sync",
    response_model=GmailSyncOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def sincronizar_gmail(
    tareas: BackgroundTasks,
    payload: GmailSyncIn | None = None,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> GmailSyncOut:
    """Dispara una sincronizacion. Responde 202: el trabajo sigue en segundo plano."""
    estado = _estado_de_gmail(scope)
    if estado is None or not estado.token_blob:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Gmail no esta autorizado en esta empresa. Conectarlo desde Ajustes.",
        )

    candado = _candado_de(scope.tenant_id)
    if not candado.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya hay una sincronizacion en curso.",
        )

    opciones = payload or GmailSyncIn()
    estado.status = "sincronizando"
    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:sync-manual",
            target="gmail",
            detail={"completo": opciones.full},
        )
    )
    scope.session.commit()

    tareas.add_task(_sync_en_segundo_plano, scope.tenant_id, opciones.limit, opciones.full)
    return GmailSyncOut(status="sincronizando", account=estado.account)


@router.delete("/connectors/gmail", response_model=GmailSyncOut)
def desconectar_gmail(
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> GmailSyncOut:
    """Revoca la autorizacion y borra el token. **Conserva los correos ingeridos.**

    Los correos ya ingeridos sostienen los perfiles de la capa 1 y el grafo de la
    capa 2: borrarlos al desconectar degradaria la deteccion sobre el resto de la
    empresa. Quien quiera eliminar el contenido usa la politica de conservacion,
    que es una decision distinta (ver ``retencion.py``).
    """
    estado = _estado_de_gmail(scope)
    if estado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hay conector de Gmail."
        )

    candado = _candado_de(scope.tenant_id)
    if candado.locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hay una sincronizacion en curso: esperar a que termine.",
        )

    try:
        credenciales = gmail_cli._load_credentials(settings, scope.tenant_id)
        gmail_web.revoke_token(credenciales)
    except Exception:
        # Best-effort: si no se pudo avisar a Google, igual hay que borrar el
        # token local. Dejarlo seria lo peor de los dos mundos.
        logger.info("no se pudo revocar el token de Gmail en Google; se borra el local")

    casilla = estado.account
    estado.token_blob = None
    estado.status = "desconectado"
    estado.history_id = None
    estado.account = ""
    estado.last_error = ""

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:desconectado",
            target="gmail",
            detail={"casilla": casilla},
        )
    )
    scope.session.commit()
    return GmailSyncOut(status="desconectado", account="")


# --------------------------------------------------------------------------- #
# Outlook y Microsoft 365 (Microsoft Graph)
# --------------------------------------------------------------------------- #
#
# El mismo recorrido que Gmail con las mismas garantias -state de un solo uso,
# PKCE, token cifrado, candado compartido, baja que conserva los correos- y los
# mismos esquemas de entrada y salida. Lo que cambia esta en ``ingest/graph.py``.


@router.post("/connectors/outlook/authorize/start", response_model=GmailAuthStartOut)
def iniciar_autorizacion_de_outlook(
    payload: GmailAuthStartIn,
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> GmailAuthStartOut:
    """URL de consentimiento de Microsoft, con PKCE (S256) y un ``state`` nuevo."""
    casilla = payload.account.strip().lower()
    state, _ = generar_token()
    fila = OAuthState(
        state=state,
        provider=graph.PROVIDER,
        initiated_by=usuario.email,
        return_to=payload.return_to,
        account=casilla,
        expires_at=datetime.now() + VIDA_DEL_STATE,
    )
    scope.add(fila)

    try:
        url, fila.code_verifier = graph.build_authorization_url(settings, state, casilla)
    except graph.GraphNotConfigured as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:oauth-iniciado",
            target=graph.PROVIDER,
            detail={"casilla": casilla},
        )
    )
    scope.session.commit()
    return GmailAuthStartOut(authorization_url=url, expires_in=int(VIDA_DEL_STATE.total_seconds()))


@router.get("/connectors/outlook/callback", include_in_schema=False)
def callback_de_outlook(
    state: str = "",
    code: str = "",
    error: str = "",
    session=Depends(get_db),
    settings: Settings = Depends(get_config),
) -> RedirectResponse:
    """Recibe la respuesta de Microsoft. Mismo contrato que ``callback_de_gmail``:
    siempre redirige, y el resultado viaja como ``?outlook=ok|error``."""
    base = settings.frontend_url.rstrip("/")

    def _volver(destino: str, **params: str) -> RedirectResponse:
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return RedirectResponse(url=f"{base}/{destino}?{query}", status_code=302)

    fila = None
    if state:
        fila = session.query(OAuthState).filter(OAuthState.state == state).one_or_none()

    # Un state de Gmail no sirve para el callback de Outlook: cada flujo canjea
    # solo los suyos.
    if (
        fila is None
        or fila.used
        or fila.provider != graph.PROVIDER
        or fila.expires_at <= datetime.now()
    ):
        return _volver("ajustes", outlook="error", motivo="estado_invalido")

    destino = fila.return_to or "ajustes"
    fila.used = True
    session.commit()

    if error or not code:
        return _volver(destino, outlook="error", motivo="acceso_denegado")

    scope = TenantScope(session, fila.tenant_id)
    try:
        credencial = graph.exchange_code(settings, code, fila.code_verifier)
        casilla = graph.fetch_profile(credencial)
    except graph.GraphNotConfigured:
        return _volver(destino, outlook="error", motivo="configuracion_incompleta")
    except Exception:  # pragma: no cover - depende de Microsoft
        logger.exception("fallo el canje del codigo de OAuth de Outlook")
        return _volver(destino, outlook="error", motivo="canje_fallido")

    estado = _estado_de(scope, graph.PROVIDER)
    if estado is None:
        estado = ConnectorState(provider=graph.PROVIDER)
        scope.add(estado)
    graph.store_credentials(fila.tenant_id, credencial, session=session)
    estado.status = "conectado"
    estado.account = casilla
    # Sin corte: la primera sincronizacion trae el historial por fecha (ver el
    # comentario equivalente en callback_de_gmail).
    estado.delta_link = None
    estado.last_error = ""

    if scope.first(scope.select(Mailbox).where(Mailbox.email == casilla)) is None:
        scope.add(
            Mailbox(email=casilla, display_name=casilla.split("@")[0], role="casilla conectada")
        )

    scope.add(
        AuditLog(
            actor=fila.initiated_by or "sistema",
            action="conector:autorizado",
            target=graph.PROVIDER,
            detail={"casilla": casilla},
        )
    )
    session.commit()

    return _volver(destino, outlook="ok", cuenta=casilla)


@router.post(
    "/connectors/outlook/sync",
    response_model=GmailSyncOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def sincronizar_outlook(
    tareas: BackgroundTasks,
    payload: GmailSyncIn | None = None,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> GmailSyncOut:
    """Dispara una sincronizacion de Outlook. 202: sigue en segundo plano."""
    estado = _estado_de(scope, graph.PROVIDER)
    if estado is None or not estado.token_blob:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Outlook no esta autorizado en esta empresa. Conectarlo desde Ajustes.",
        )

    candado = _candado_de(scope.tenant_id)
    if not candado.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya hay una sincronizacion en curso.",
        )

    opciones = payload or GmailSyncIn()
    estado.status = "sincronizando"
    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:sync-manual",
            target=graph.PROVIDER,
            detail={"completo": opciones.full},
        )
    )
    scope.session.commit()

    tareas.add_task(
        _sync_en_segundo_plano, scope.tenant_id, opciones.limit, opciones.full, graph.PROVIDER
    )
    return GmailSyncOut(provider=graph.PROVIDER, status="sincronizando", account=estado.account)


@router.delete("/connectors/outlook", response_model=GmailSyncOut)
def desconectar_outlook(
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> GmailSyncOut:
    """Borra el token local. **Conserva los correos ingeridos.**

    Microsoft no ofrece un endpoint para que la aplicacion revoque un
    consentimiento delegado de una cuenta personal: el retiro lo hace la persona
    desde su cuenta (o el administrador de la organizacion). Borrar el token es
    lo que si esta en manos de la plataforma, y sin el no hay acceso.
    """
    estado = _estado_de(scope, graph.PROVIDER)
    if estado is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hay conector de Outlook."
        )

    if _candado_de(scope.tenant_id).locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hay una sincronizacion en curso: esperar a que termine.",
        )

    casilla = estado.account
    estado.token_blob = None
    estado.status = "desconectado"
    estado.delta_link = None
    estado.account = ""
    estado.last_error = ""

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:desconectado",
            target=graph.PROVIDER,
            detail={"casilla": casilla},
        )
    )
    scope.session.commit()
    return GmailSyncOut(provider=graph.PROVIDER, status="desconectado", account="")


@router.post("/connectors/{provider}/declare")
def declarar_conector(
    provider: str,
    payload: ConnectorDeclareIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> dict:
    """Deja asentada la casilla elegida antes de autorizar.

    Sigue existiendo aunque el panel ya pueda autorizar de verdad: el alta guarda
    la eleccion en el paso 4 y el flujo OAuth puede abandonarse a mitad de camino
    (la pantalla de Google es de Google). Que la eleccion sobreviva a eso es lo
    que permite retomar el alta donde quedo.
    """
    if provider not in PROVEEDORES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Proveedor no soportado. Disponibles: {', '.join(PROVEEDORES)}.",
        )

    fila = scope.first(scope.select(ConnectorState).where(ConnectorState.provider == provider))
    if fila is None:
        fila = ConnectorState(provider=provider)
        scope.add(fila)
    fila.account = payload.account.strip().lower()
    # ``status`` puede venir en None en una fila recien construida: el
    # "desconectado" del modelo es un default de columna que la base aplica en el
    # INSERT, no un valor de atributo. Sin contemplarlo, declarar una casilla por
    # primera vez dejaba el conector en "desconectado" y el paso 4 del alta
    # mostraba que no habia pasado nada.
    if fila.status in (None, "", "desconectado"):
        fila.status = "pendiente de autorizacion"

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="conector:declarar",
            target=provider,
            detail={"casilla": fila.account},
        )
    )
    scope.session.commit()
    return {"provider": provider, "status": fila.status, "account": fila.account}


# --------------------------------------------------------------------------- #
# Sincronizacion periodica (opcional)
# --------------------------------------------------------------------------- #


async def sincronizar_periodicamente(intervalo_minutos: int) -> None:
    """Bucle de sincronizacion automatica. Lo arranca el lifespan si esta activo.

    Reutiliza el mismo candado que el sync manual: si el usuario disparo uno a
    mano, el ciclo automatico saltea ese tenant en lugar de encolarse.
    """
    import asyncio

    from sqlalchemy import select

    from antiphishing.models_db import Tenant

    while True:
        await asyncio.sleep(intervalo_minutos * 60)
        try:
            with session_scope() as session:
                tenants = list(session.execute(select(Tenant.id).order_by(Tenant.id)).scalars())
                pendientes = []
                for tenant_id in tenants:
                    scope = TenantScope(session, tenant_id)
                    for proveedor in ("gmail", graph.PROVIDER):
                        estado = _estado_de(scope, proveedor)
                        if (
                            estado is not None
                            and estado.token_blob
                            and estado.status != "desconectado"
                        ):
                            pendientes.append((tenant_id, proveedor))

            for tenant_id, proveedor in pendientes:
                if _candado_de(tenant_id).acquire(blocking=False):
                    await asyncio.to_thread(
                        _sync_en_segundo_plano, tenant_id, None, False, proveedor
                    )
                else:
                    logger.debug(
                        "sync automatico de %s salteado para %s: ya hay uno en curso",
                        proveedor,
                        tenant_id,
                    )
        except Exception:  # pragma: no cover - el bucle no debe morir nunca
            logger.exception("fallo un ciclo de sincronizacion automatica")


def intervalo_configurado() -> int:
    return get_settings().gmail_sync_interval_minutes
