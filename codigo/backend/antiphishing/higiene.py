"""Verificacion de higiene minima en el alta (RF-17) y exposicion por persona (RF-14).

Dos piezas del panel que el User Research pidio y que no son deteccion:

- **Higiene minima (E5).** Cinco controles basicos que un tecnico revisa al llegar
  a una PyME. Se responden en el alta y cada uno pendiente trae su recomendacion
  concreta, de modo que la plataforma entrega valor el primer dia, antes de que
  el contexto del motor madure.
- **Personas reincidentes (E2, E4, E6).** Quien confirmo como legitimo un correo
  que despues alguien de la empresa reporto. No es para senalar a nadie: es para
  ofrecerle proteccion diferenciada (umbral mas sensible, acompanamiento), que es
  lo que hacen las grandes organizaciones relevadas con sus usuarios de riesgo.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from antiphishing.models_db import Feedback, HygieneItem, Message
from antiphishing.tenancy import TenantScope

CONTROLES: tuple[tuple[str, str, str], ...] = (
    (
        "doble_factor",
        "Todas las casillas tienen activada la verificacion en dos pasos",
        "Activa la verificacion en dos pasos en cada casilla: es la medida que mas "
        "reduce el robo de cuentas.",
    ),
    (
        "accesos_compartidos",
        "Nadie comparte la contrasena de una casilla con otra persona",
        "Si varias personas usan una casilla, usa delegacion o un grupo en lugar de "
        "compartir la contrasena.",
    ),
    (
        "bloqueo_dispositivos",
        "Las computadoras y celulares con acceso al correo se bloquean solos",
        "Configura el bloqueo automatico de pantalla en todos los dispositivos con "
        "acceso al correo o al homebanking.",
    ),
    (
        "verificacion_cambios_bancarios",
        "Los cambios de datos bancarios se confirman por un canal distinto del correo",
        "Defini una regla escrita: ningun cambio de CBU se aplica sin confirmarlo por "
        "telefono con un contacto que ya tenias guardado.",
    ),
    (
        "dmarc_publicado",
        "El dominio de la empresa publica SPF, DKIM y DMARC",
        "Pedile a quien administra el dominio que publique SPF, DKIM y DMARC: evita que "
        "terceros envien correo en nombre de la empresa.",
    ),
)
RESPUESTAS = ("si", "no", "no_se")


@dataclass
class EstadoDeControl:
    item: str
    descripcion: str
    respuesta: str
    recomendacion: str | None


def estado_de_higiene(scope: TenantScope) -> tuple[list[EstadoDeControl], float]:
    """Lista de controles con su respuesta y el porcentaje cumplido."""
    respondidos = {h.item: h.answer for h in scope.all(scope.select(HygieneItem))}
    estado = []
    for item, descripcion, recomendacion in CONTROLES:
        respuesta = respondidos.get(item, "no_se")
        estado.append(
            EstadoDeControl(
                item=item,
                descripcion=descripcion,
                respuesta=respuesta,
                recomendacion=None if respuesta == "si" else recomendacion,
            )
        )
    cumplidos = sum(1 for e in estado if e.respuesta == "si")
    return estado, cumplidos / len(CONTROLES)


def registrar_respuesta(scope: TenantScope, item: str, respuesta: str, actor: str) -> None:
    if item not in {c[0] for c in CONTROLES}:
        raise ValueError(f"control desconocido: {item}")
    if respuesta not in RESPUESTAS:
        raise ValueError(f"respuesta invalida: {respuesta}")
    fila = scope.first(scope.select(HygieneItem).where(HygieneItem.item == item))
    if fila is None:
        fila = HygieneItem(item=item)
        scope.add(fila)
    fila.answer = respuesta
    fila.actor = actor
    fila.updated_at = datetime.now()


def personas_reincidentes(scope: TenantScope) -> list[tuple[str, int]]:
    """Quien confirmo como legitimo un correo de un remitente que despues fue reportado.

    Se cuenta por remitente reportado: confirmar tres correos del mismo impostor
    es una sola reincidencia de criterio, no tres.
    """
    filas = scope.all(scope.select(Feedback).order_by(Feedback.created_at))
    remitente_de: dict[int, str] = {}
    for fb in filas:
        if fb.message_pk not in remitente_de:
            mensaje = scope.get(Message, fb.message_pk)
            remitente_de[fb.message_pk] = mensaje.sender_email.lower() if mensaje else ""

    reportes: dict[str, datetime] = {}
    for fb in filas:
        if fb.action == "reportar":
            remitente = remitente_de[fb.message_pk]
            reportes.setdefault(remitente, fb.created_at)

    casos: set[tuple[str, str]] = set()
    for fb in filas:
        remitente = remitente_de[fb.message_pk]
        if fb.action == "legitimo" and remitente in reportes and fb.actor:
            casos.add((fb.actor, remitente))
    return Counter(actor for actor, _ in casos).most_common()
