"""Autenticacion: login, sesion, contrasena e invitaciones.

Dos decisiones de diseno que conviene leer antes que el codigo:

**El login no distingue "no existe" de "contrasena incorrecta".** Ambos casos
devuelven el mismo 401, y cuando el correo no existe igual se verifica una
contrasena contra un hash de descarte, para que tampoco el tiempo de respuesta
delate cuales direcciones tienen cuenta. Es la misma filosofia del 404 de
``tenancy.py``: leer una fila ajena es indistinguible de leer una inexistente.

**Las invitaciones no viajan por correo.** El prototipo no envia mails, asi que
invitar genera un link que el propietario copia y comparte por el canal que
quiera. El token del link se muestra una sola vez y la base guarda solo su hash,
igual que las sesiones.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from antiphishing.api.deps import get_auth_session, get_config, get_current_user
from antiphishing.api.schemas import (
    AceptarInvitacionIn,
    CambioDeContrasenaIn,
    InvitacionOut,
    LoginIn,
    LoginOut,
    SesionOut,
    TenantResumen,
    TokenDeExtensionOut,
    UserOut,
)
from antiphishing.config import Settings
from antiphishing.db import get_db
from antiphishing.models_db import AuditLog, AuthSession, Tenant, TenantProfile, User
from antiphishing.seguridad import (
    generar_token,
    hash_de_token,
    hashear_contrasena,
    necesita_rehash,
    verificar_contrasena,
)

router = APIRouter(tags=["autenticacion"])

_CREDENCIAL_INVALIDA = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Correo o contrasena incorrectos.",
)

_INVITACION_INVALIDA = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND,
    # Mensaje unico para inexistente, vencida y ya usada: un link de invitacion
    # no debe servir para sondear cuales direcciones tienen cuenta pendiente.
    detail="La invitacion no existe o ya no es valida.",
)


def user_out(usuario: User) -> UserOut:
    casilla = usuario.mailbox
    return UserOut(
        id=usuario.id or 0,
        email=usuario.email,
        full_name=usuario.full_name,
        role=usuario.role,
        status=usuario.status,
        invited_by=usuario.invited_by,
        mailbox_id=usuario.mailbox_id,
        mailbox_email=casilla.email if casilla is not None else "",
        has_access=usuario.password_hash is not None,
        created_at=usuario.created_at or datetime.now(),
        last_access_at=usuario.last_access_at,
    )


def _resumen(tenant: Tenant) -> TenantResumen:
    return TenantResumen(id=tenant.id, name=tenant.name, domains=list(tenant.domains or ()))


def crear_sesion(
    session: Session,
    usuario: User,
    settings: Settings,
    client: str = "web",
    ttl_hours: int | None = None,
) -> tuple[str, datetime]:
    """Emite una sesion nueva. Devuelve el token en claro (unica vez) y su vencimiento."""
    token, token_hash = generar_token()
    vence = datetime.now() + timedelta(hours=ttl_hours or settings.session_ttl_hours)
    session.add(
        AuthSession(
            tenant_id=usuario.tenant_id,
            user_id=usuario.id,
            token_hash=token_hash,
            client=client,
            expires_at=vence,
        )
    )
    return token, vence


@router.post("/auth/login", response_model=LoginOut)
def login(
    payload: LoginIn,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_config),
) -> LoginOut:
    """Inicia sesion con correo y contrasena.

    El correo es unico **por tenant**, no globalmente: la misma persona puede
    administrar varias empresas. Si la contrasena valida en mas de una, se
    devuelven las candidatas y el cliente reintenta eligiendo ``tenant_id``.
    """
    email = payload.email.strip().lower()
    filas = session.execute(select(User).where(User.email == email)).scalars().all()

    candidatas = [
        fila
        for fila in filas
        if fila.password_hash is not None
        and fila.status == "activo"
        and verificar_contrasena(fila.password_hash, payload.password)
    ]
    if not filas:
        # Mismo costo que una verificacion real: el tiempo de respuesta no debe
        # decir cuales direcciones tienen cuenta.
        verificar_contrasena(None, payload.password)

    if payload.tenant_id:
        candidatas = [fila for fila in candidatas if fila.tenant_id == payload.tenant_id]

    if not candidatas:
        raise _CREDENCIAL_INVALIDA

    if len(candidatas) > 1:
        empresas = []
        for fila in candidatas:
            tenant = session.get(Tenant, fila.tenant_id)
            if tenant is not None:
                empresas.append(_resumen(tenant))
        return LoginOut(requiere_empresa=True, empresas=empresas)

    usuario = candidatas[0]
    if necesita_rehash(usuario.password_hash or ""):
        usuario.password_hash = hashear_contrasena(payload.password)
    usuario.last_access_at = datetime.now()
    token, _ = crear_sesion(session, usuario, settings)
    session.add(
        AuditLog(
            tenant_id=usuario.tenant_id,
            actor=usuario.email,
            action="sesion:login",
            target=usuario.email,
            detail={},
        )
    )
    session.commit()

    tenant = session.get(Tenant, usuario.tenant_id)
    assert tenant is not None
    return LoginOut(token=token, usuario=user_out(usuario), tenant=_resumen(tenant))


@router.post("/auth/logout")
def logout(
    auth: AuthSession | None = Depends(get_auth_session),
    session: Session = Depends(get_db),
) -> dict:
    """Revoca la sesion del token presentado. Efecto inmediato."""
    if auth is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Hace falta iniciar sesion.",
        )
    auth.revoked_at = datetime.now()
    usuario = session.get(User, auth.user_id)
    session.add(
        AuditLog(
            tenant_id=auth.tenant_id,
            actor=usuario.email if usuario else "desconocido",
            action="sesion:logout",
            target=usuario.email if usuario else "",
            detail={},
        )
    )
    session.commit()
    return {"revocada": True}


@router.get("/auth/session", response_model=SesionOut)
def session_info(
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> SesionOut:
    """Quien soy: usuario, empresa, rol y politica de visibilidad de la sesion."""
    tenant = session.get(Tenant, usuario.tenant_id)
    assert tenant is not None
    perfil = session.execute(
        select(TenantProfile).where(TenantProfile.tenant_id == usuario.tenant_id)
    ).scalar_one_or_none()
    casilla = usuario.mailbox
    return SesionOut(
        usuario=user_out(usuario),
        tenant=_resumen(tenant),
        rol=usuario.role,
        visibilidad=perfil.content_visibility if perfil is not None else "intermedio",
        casilla_vinculada=casilla.email if casilla is not None else None,
        demo=bool(getattr(usuario, "es_demo", False)),
    )


@router.post("/auth/password")
def cambiar_contrasena(
    payload: CambioDeContrasenaIn,
    usuario: User = Depends(get_current_user),
    auth: AuthSession | None = Depends(get_auth_session),
    session: Session = Depends(get_db),
) -> dict:
    """Cambia la contrasena y revoca las demas sesiones de la cuenta."""
    if usuario.id is None or usuario.password_hash is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La cuenta no tiene contrasena que cambiar.",
        )
    if not verificar_contrasena(usuario.password_hash, payload.actual):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contrasena actual no coincide.",
        )

    usuario.password_hash = hashear_contrasena(payload.nueva)

    # Toda otra sesion viva muere: si la contrasena se cambio porque se filtro,
    # el atacante con una sesion abierta no debe sobrevivir al cambio.
    ahora = datetime.now()
    otras = session.execute(
        select(AuthSession).where(
            AuthSession.user_id == usuario.id,
            AuthSession.revoked_at.is_(None),
        )
    ).scalars()
    for fila in otras:
        if auth is None or fila.id != auth.id:
            fila.revoked_at = ahora

    session.add(
        AuditLog(
            tenant_id=usuario.tenant_id,
            actor=usuario.email,
            action="cuenta:cambio-de-contrasena",
            target=usuario.email,
            detail={},
        )
    )
    session.commit()
    return {"actualizada": True}


@router.post(
    "/auth/tokens/extension",
    response_model=TokenDeExtensionOut,
    status_code=status.HTTP_201_CREATED,
)
def crear_token_de_extension(
    usuario: User = Depends(get_current_user),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_config),
) -> TokenDeExtensionOut:
    """Token de larga vida para la extension de Chrome. Se muestra una sola vez.

    Cualquier rol puede pedirlo: la extension analiza el correo que el propio
    usuario tiene abierto, con los permisos de su rol. Vence a los 90 dias; se
    revoca suspendiendo la cuenta o cambiando la contrasena.
    """
    if usuario.id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El modo demo no tiene sesiones personales: inicia sesion real.",
        )
    token, vence = crear_sesion(session, usuario, settings, client="extension", ttl_hours=24 * 90)
    session.add(
        AuditLog(
            tenant_id=usuario.tenant_id,
            actor=usuario.email,
            action="sesion:token-extension",
            target=usuario.email,
            detail={"vence": vence.isoformat()},
        )
    )
    session.commit()
    return TokenDeExtensionOut(token=token, vence=vence)


# --------------------------------------------------------------------------- #
# Invitaciones (publicas: la identidad sale del token del link)
# --------------------------------------------------------------------------- #


def _invitacion_vigente(session: Session, token: str) -> User:
    fila = session.execute(
        select(User).where(User.invite_token_hash == hash_de_token(token))
    ).scalar_one_or_none()
    if (
        fila is None
        or fila.invite_expires_at is None
        or fila.invite_expires_at <= datetime.now()
        or fila.status == "suspendido"
    ):
        raise _INVITACION_INVALIDA
    return fila


@router.get("/invitaciones/{token}", response_model=InvitacionOut)
def ver_invitacion(token: str, session: Session = Depends(get_db)) -> InvitacionOut:
    """Que hay detras del link, antes de aceptar: quien y a que empresa."""
    fila = _invitacion_vigente(session, token)
    tenant = session.get(Tenant, fila.tenant_id)
    return InvitacionOut(
        email=fila.email,
        full_name=fila.full_name,
        empresa=tenant.name if tenant else "",
        vence=fila.invite_expires_at,
    )


@router.post("/invitaciones/{token}/aceptar", response_model=LoginOut)
def aceptar_invitacion(
    token: str,
    payload: AceptarInvitacionIn,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_config),
) -> LoginOut:
    """Activa la cuenta: fija la contrasena, consume el token y deja la sesion iniciada."""
    fila = _invitacion_vigente(session, token)

    fila.password_hash = hashear_contrasena(payload.password)
    if payload.full_name.strip():
        fila.full_name = payload.full_name.strip()
    fila.status = "activo"
    # Un solo uso: el hash se borra al aceptar, el mismo link no sirve dos veces.
    fila.invite_token_hash = None
    fila.invite_expires_at = None
    fila.last_access_at = datetime.now()

    sesion, _ = crear_sesion(session, fila, settings)
    session.add(
        AuditLog(
            tenant_id=fila.tenant_id,
            actor=fila.email,
            action="cuenta:activar",
            target=fila.email,
            detail={},
        )
    )
    session.commit()

    tenant = session.get(Tenant, fila.tenant_id)
    assert tenant is not None
    return LoginOut(token=sesion, usuario=user_out(fila), tenant=_resumen(tenant))
