"""Notificaciones (RF-10), exposicion por persona (RF-14), reporte de valor (RF-15) e higiene (RF-17)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from antiphishing.api.deps import get_current_user, get_scope, requiere_rol
from antiphishing.higiene import estado_de_higiene, personas_reincidentes, registrar_respuesta
from antiphishing.models_db import Message, Notification, User
from antiphishing.reporte_valor import generar_reporte
from antiphishing.tenancy import TenantScope

router = APIRouter(tags=["notificaciones y reporte de valor"])


class NotificacionOut(BaseModel):
    id: int
    message_id: int
    level: str
    reason: str
    remitente: str
    casilla: str
    created_at: datetime
    read_at: datetime | None


class NotificacionesOut(BaseModel):
    sin_leer: int
    notificaciones: list[NotificacionOut]


@router.get("/notificaciones", response_model=NotificacionesOut)
def listar_notificaciones(
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(get_current_user),
) -> NotificacionesOut:
    """Avisos de la cuenta en sesion, los no leidos primero.

    Solo referencias: remitente y casilla, nunca el asunto ni el cuerpo. El
    contenido se abre en el detalle del mensaje, donde rige la politica de
    visibilidad del tenant.
    """
    filas = scope.all(
        scope.select(Notification)
        .where(Notification.user_id == usuario.id)
        .order_by(Notification.read_at.is_not(None), Notification.created_at.desc())
        .limit(100)
    )
    salida: list[NotificacionOut] = []
    for fila in filas:
        mensaje = scope.get(Message, fila.message_pk)
        if mensaje is None:
            continue
        salida.append(
            NotificacionOut(
                id=fila.id,
                message_id=fila.message_pk,
                level=fila.level,
                reason=fila.reason,
                remitente=mensaje.sender_email,
                casilla=mensaje.mailbox,
                created_at=fila.created_at,
                read_at=fila.read_at,
            )
        )
    return NotificacionesOut(
        sin_leer=sum(1 for n in salida if n.read_at is None), notificaciones=salida
    )


@router.post("/notificaciones/{notificacion_id}/leida", response_model=NotificacionOut)
def marcar_leida(
    notificacion_id: int,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(get_current_user),
) -> NotificacionOut:
    fila = scope.get(Notification, notificacion_id)
    # Una notificacion ajena es indistinguible de una inexistente.
    if fila is None or fila.user_id != usuario.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No encontrada.")
    if fila.read_at is None:
        fila.read_at = datetime.now()
        scope.session.commit()
    mensaje = scope.get(Message, fila.message_pk)
    return NotificacionOut(
        id=fila.id,
        message_id=fila.message_pk,
        level=fila.level,
        reason=fila.reason,
        remitente=mensaje.sender_email if mensaje else "",
        casilla=mensaje.mailbox if mensaje else "",
        created_at=fila.created_at,
        read_at=fila.read_at,
    )


@router.get("/reportes/valor")
def reporte_de_valor(
    dias: int = Query(30, ge=1, le=366),
    ticket_medio: float = Query(0.0, ge=0.0, description="Ticket medio de pago declarado, en USD"),
    scope: TenantScope = Depends(get_scope),
    _usuario: User = Depends(requiere_rol("analista")),
) -> dict[str, object]:
    """Reporte periodico de valor del tenant (RF-15)."""
    return generar_reporte(scope, dias=dias, ticket_medio=ticket_medio).as_dict()


class ControlOut(BaseModel):
    item: str
    descripcion: str
    respuesta: str
    recomendacion: str | None


class HigieneOut(BaseModel):
    cumplimiento: float
    controles: list[ControlOut]


class RespuestaIn(BaseModel):
    respuesta: str


@router.get("/higiene", response_model=HigieneOut)
def consultar_higiene(
    scope: TenantScope = Depends(get_scope),
    _usuario: User = Depends(requiere_rol("analista")),
) -> HigieneOut:
    """Verificacion de higiene minima del alta (RF-17)."""
    estado, cumplimiento = estado_de_higiene(scope)
    return HigieneOut(
        cumplimiento=cumplimiento,
        controles=[ControlOut(**e.__dict__) for e in estado],
    )


@router.put("/higiene/{item}", response_model=HigieneOut)
def responder_control(
    item: str,
    payload: RespuestaIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> HigieneOut:
    try:
        registrar_respuesta(scope, item, payload.respuesta, usuario.email)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    scope.session.commit()
    estado, cumplimiento = estado_de_higiene(scope)
    return HigieneOut(
        cumplimiento=cumplimiento,
        controles=[ControlOut(**e.__dict__) for e in estado],
    )


@router.get("/reportes/exposicion")
def exposicion_por_persona(
    scope: TenantScope = Depends(get_scope),
    _usuario: User = Depends(requiere_rol("administrador")),
) -> dict[str, object]:
    """Casillas mas atacadas y personas reincidentes (RF-14), para proteccion diferenciada."""
    reporte = generar_reporte(scope, dias=90)
    return {
        "casillas_mas_atacadas": reporte.casillas_mas_atacadas,
        "personas_reincidentes": personas_reincidentes(scope),
    }
