"""Dependencias compartidas de la API.

El tenant sale de la **sesion autenticada**: el cliente presenta un token
``Authorization: Bearer tero_...`` emitido por el login, la base guarda solo el
hash de ese token, y la fila de sesion determina usuario y tenant. Esto salda la
limitacion historica del prototipo (el header ``X-Tenant-Id`` que elegia el
cliente); ver ``seguridad.py`` para la eleccion de primitivas.

Queda un unico camino sin sesion: el **modo demo** (``AP_DEMO_MODE``), pensado
para la exposicion de la tesis. Con el flag activo y sin header ``Authorization``
el tenant se resuelve como antes -``X-Tenant-Id`` o el primero- y el usuario
efectivo es el primer propietario de esa empresa. ``warn_if_insecure()`` lo
denuncia al arrancar, porque es exactamente la vulnerabilidad que el login vino
a cerrar.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from antiphishing.api.schemas import JERARQUIA_DE_ROLES
from antiphishing.api.serializers import PoliticaDeContenido
from antiphishing.config import Settings, get_settings
from antiphishing.db import get_db
from antiphishing.models_db import AuthSession, Tenant, TenantProfile, User
from antiphishing.pipeline import AnalysisPipeline
from antiphishing.seguridad import PREFIJO_DE_TOKEN, hash_de_token
from antiphishing.tenancy import TenantScope

# Cada request con sesion refresca last_used_at, pero no en cada hit: una
# escritura por request convertiria toda lectura en escritura sobre SQLite.
_INTERVALO_DE_REFRESCO = timedelta(minutes=5)

# Se declara el esquema de seguridad en lugar de leer el header a mano por una
# razon practica: asi ``/docs`` muestra el boton "Authorize" y se puede pegar el
# token UNA vez y recorrer toda la API haciendo clic. Leyendolo como un header
# suelto, Swagger obliga a copiarlo en cada endpoint, que es tan incomodo que
# nadie prueba nada. ``auto_error=False`` porque la ausencia de credencial no es
# un error en si: la decide ``get_current_user`` segun el modo demo.
_esquema_bearer = HTTPBearer(
    scheme_name="Sesion de Tero",
    description="Token que devuelve POST /api/auth/login (empieza con 'tero_').",
    auto_error=False,
)


def get_config() -> Settings:
    return get_settings()


def get_auth_session(
    credencial: HTTPAuthorizationCredentials | None = Depends(_esquema_bearer),
    session: Session = Depends(get_db),
) -> AuthSession | None:
    """Sesion viva del request, o None si no presento token.

    Un token invalido, vencido o revocado es un 401 explicito, no un None: el
    cliente tiene que enterarse de que su sesion murio, no ver datos de otro
    contexto.
    """
    if credencial is None:
        return None

    token = credencial.credentials
    if not token.startswith(PREFIJO_DE_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credencial invalida. Se espera 'Authorization: Bearer tero_...'.",
        )

    # Unica consulta legitima fuera de TenantScope junto con el lookup del
    # tenant: es la que determina a que tenant pertenece el request.
    fila = session.execute(
        select(AuthSession).where(AuthSession.token_hash == hash_de_token(token))
    ).scalar_one_or_none()

    ahora = datetime.now()
    if fila is None or fila.revoked_at is not None or fila.expires_at <= ahora:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La sesion expiro o fue revocada. Inicia sesion de nuevo.",
        )

    if ahora - fila.last_used_at > _INTERVALO_DE_REFRESCO:
        fila.last_used_at = ahora
        session.commit()

    return fila


def get_current_user(
    auth: AuthSession | None = Depends(get_auth_session),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_config),
    # Solo lo usa el modo demo. Fuera del esquema publico a proposito: no es
    # parte del contrato de la API, y anunciarlo en cada endpoint de /docs seria
    # documentar como valida una via que con autenticacion activa no hace nada.
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id", include_in_schema=False),
) -> User:
    """Usuario del request. Sin sesion: 401, salvo modo demo."""
    if auth is not None:
        usuario = session.get(User, auth.user_id)
        if usuario is None or usuario.status != "activo":
            # La cuenta se borro o suspendio con la sesion viva: se revoca aca,
            # para que la proxima peticion ya ni encuentre la fila.
            auth.revoked_at = datetime.now()
            session.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="La cuenta ya no esta activa.",
            )
        return usuario

    if settings.demo_mode:
        return _usuario_demo(session, x_tenant_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Hace falta iniciar sesion.",
    )


def _usuario_demo(session: Session, x_tenant_id: str | None) -> User:
    """El usuario implicito del modo demo: primer propietario del tenant.

    Resuelve el tenant como el prototipo original: header ``X-Tenant-Id`` o el
    primero de la base, para que el conmutador de empresas de la exposicion siga
    funcionando. Si la empresa no tiene propietario, se fabrica un usuario
    transitorio (no persistido) con ese rol.
    """
    if x_tenant_id:
        tenant = session.get(Tenant, x_tenant_id)
        if tenant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"El tenant '{x_tenant_id}' no existe.",
            )
        tenant_id = tenant.id
    else:
        primero = session.execute(select(Tenant).order_by(Tenant.id)).scalars().first()
        if primero is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="No hay tenants cargados. Correr 'make seed'.",
            )
        tenant_id = primero.id

    propietario = (
        session.execute(
            select(User)
            .where(User.tenant_id == tenant_id, User.role == "propietario")
            .order_by(User.id)
        )
        .scalars()
        .first()
    )
    if propietario is None:
        propietario = User(
            tenant_id=tenant_id,
            email="demo@tero.local",
            full_name="Demo",
            role="propietario",
            status="activo",
        )
    propietario.es_demo = True  # atributo transitorio, lo lee GET /api/auth/session
    return propietario


def get_scope(
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> TenantScope:
    return TenantScope(session, usuario.tenant_id)


def requiere_rol(minimo: str) -> Callable[..., User]:
    """Dependencia que exige un rol minimo segun ``JERARQUIA_DE_ROLES``.

    Uso: ``usuario: User = Depends(requiere_rol("administrador"))``.
    """
    if minimo not in JERARQUIA_DE_ROLES:  # error de programacion, no de request
        raise ValueError(f"Rol desconocido: {minimo}")
    piso = JERARQUIA_DE_ROLES[minimo]

    def _verificar(usuario: User = Depends(get_current_user)) -> User:
        if JERARQUIA_DE_ROLES.get(usuario.role, -1) < piso:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Esta accion requiere rol {minimo} o superior.",
            )
        return usuario

    return _verificar


def politica_de_contenido(
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> PoliticaDeContenido:
    """Politica de visibilidad de la sesion: nivel del tenant + casilla propia."""
    perfil = session.execute(
        select(TenantProfile).where(TenantProfile.tenant_id == usuario.tenant_id)
    ).scalar_one_or_none()
    casilla = usuario.mailbox
    return PoliticaDeContenido(
        nivel=perfil.content_visibility if perfil is not None else "intermedio",
        casilla_propia=casilla.email if casilla is not None else None,
    )


def get_pipeline(scope: TenantScope = Depends(get_scope)) -> Iterator[AnalysisPipeline]:
    yield AnalysisPipeline(scope)
