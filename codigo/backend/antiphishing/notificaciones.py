"""Notificacion de alertas criticas a mas de un rol del tenant (RF-10).

El User Research encontro el mecanismo que esta funcion automatiza: en la PyME
del segmento, quien recibe el pedido de pago (la administrativa) no es quien
decide (el socio). La defensa que funciono en los casos relevados fue que el
decisor se enterara antes de que saliera la transferencia (E3). Por eso una
alerta critica se notifica a:

- la cuenta vinculada a la casilla atacada (``destinatario``), y
- las cuentas con rol propietario o administrador (``decisor``).

Los umbrales son distintos por motivo, para respetar el presupuesto de
atencion (RNF-12): la persona de la casilla recibe los avisos desde el nivel que
la empresa configuro en ``TenantProfile.notify_min_level`` (por defecto,
riesgoso); los decisores, solo los criticos. La sobrealerta destruye la senal
que el producto necesita que el usuario atienda.

Es idempotente: reevaluar un correo no duplica avisos.
"""

from __future__ import annotations

from antiphishing.config import RiskLevel
from antiphishing.models_db import Mailbox, Message, Notification, TenantProfile, User, Verdict
from antiphishing.tenancy import TenantScope

ROLES_DECISORES = ("propietario", "administrador")
NIVEL_MINIMO_DECISOR = RiskLevel.CRITICAL
NIVEL_MINIMO_DESTINATARIO_POR_DEFECTO = RiskLevel.RISKY


def _alcanza(nivel: str, minimo: str) -> bool:
    orden = RiskLevel.ORDER
    return nivel in orden and minimo in orden and orden.index(nivel) >= orden.index(minimo)


def destinatarios_de(scope: TenantScope, message: Message) -> list[tuple[User, str]]:
    """Cuentas que deben enterarse de una alerta sobre ``message``, con el motivo."""
    usuarios = scope.all(scope.select(User).where(User.status == "activo"))
    casilla = scope.first(scope.select(Mailbox).where(Mailbox.email == message.mailbox))

    elegidos: dict[int, tuple[User, str]] = {}
    for usuario in usuarios:
        if casilla is not None and usuario.mailbox_id == casilla.id:
            elegidos[usuario.id] = (usuario, "destinatario")
    for usuario in usuarios:
        if usuario.role in ROLES_DECISORES and usuario.id not in elegidos:
            elegidos[usuario.id] = (usuario, "decisor")
    return list(elegidos.values())


def notificar_alerta(scope: TenantScope, message: Message, verdict: Verdict) -> int:
    """Crea los avisos que correspondan a un veredicto. Devuelve cuantos creo."""
    if message.is_history or verdict.level == RiskLevel.CLEAN:
        return 0
    perfil = scope.first(scope.select(TenantProfile))
    minimo_destinatario = (
        perfil.notify_min_level
        if perfil is not None and perfil.notify_min_level in RiskLevel.ORDER
        else NIVEL_MINIMO_DESTINATARIO_POR_DEFECTO
    )

    ya_avisados = {
        n.user_id
        for n in scope.all(scope.select(Notification).where(Notification.message_pk == message.id))
    }
    creadas = 0
    for usuario, motivo in destinatarios_de(scope, message):
        if usuario.id in ya_avisados:
            continue
        minimo = minimo_destinatario if motivo == "destinatario" else NIVEL_MINIMO_DECISOR
        if not _alcanza(verdict.level, minimo):
            continue
        scope.add(
            Notification(
                user_id=usuario.id,
                message_pk=message.id,
                level=verdict.level,
                reason=motivo,
            )
        )
        creadas += 1
    return creadas
