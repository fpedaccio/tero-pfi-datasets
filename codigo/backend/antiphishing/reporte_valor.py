"""Reporte periodico de valor (RF-15).

El User Research mostro dos cosas que este reporte atiende. La primera (E5):
la seguridad se percibe como costo hundido, y el cliente renueva lo que ve
funcionar. La segunda (E4): el decisor no lee alertas sueltas, lee un resumen.
El reporte junta, para un periodo, lo que la plataforma analizo, que detecto,
de que tipo, sobre que casillas, como respondieron las personas, y una
estimacion **transparente** del monto que estuvo en juego.

La estimacion no es una promesa de ahorro. Es la exposicion: cantidad de
intentos de fraude de pago señalados en nivel riesgoso o critico, multiplicada
por el ticket medio de pago que declara la propia empresa. Se informa con su
formula al lado, para que el decisor pueda discutir el supuesto en vez de
creerle o no al numero.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from statistics import median

from antiphishing.config import RiskLevel
from antiphishing.models_db import Feedback, Message, Verdict
from antiphishing.tenancy import TenantScope

# Categoria de cada deteccion, en orden de prioridad: la primera que aplica.
CATEGORIAS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Fraude de pago (cambio de datos bancarios)", ("SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS",)),
    ("Robo de credenciales", ("SEMANTIC_INTENT_PEDIDO_CREDENCIALES",)),
    (
        "Suplantacion de identidad (nombre o dominio)",
        ("DISPLAY_NAME_", "HOMOGRAPH_", "AUTH_OWN_DOMAIN_SPOOF", "AUTH_COUNTERPART_FAIL"),
    ),
    ("Cuenta de contraparte comprometida", ("BEHAVIOR_DEVIATION_SENSITIVE_REQUEST",)),
    ("Adjunto peligroso", ("SEMANTIC_DANGEROUS_ATTACHMENT",)),
)
OTRA = "Otro intento de engano"
CATEGORIA_PAGO = CATEGORIAS[0][0]


@dataclass
class ReporteDeValor:
    desde: str
    hasta: str
    correos_analizados: int
    alertas_por_nivel: dict[str, int]
    detecciones: int
    detecciones_por_categoria: dict[str, int]
    casillas_mas_atacadas: list[tuple[str, int]]
    reportes_de_usuarios: int
    confirmaciones_de_legitimidad: int
    coincidencia_motor_usuario: float | None
    latencia_mediana_ms: float | None
    intentos_de_fraude_de_pago: int
    ticket_medio_declarado: float
    exposicion_evitada_estimada: float
    formula_exposicion: str = field(
        default="intentos de fraude de pago (nivel riesgoso o critico) x ticket medio declarado"
    )

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _codigos(veredicto: Verdict) -> set[str]:
    codigos = {b.get("code", "") for b in (veredicto.boosts or [])}
    for capa in veredicto.layers or []:
        codigos.update(s.get("code", "") for s in capa.get("signals", []))
    return codigos


def categoria_de(veredicto: Verdict) -> str:
    codigos = _codigos(veredicto)
    for nombre, prefijos in CATEGORIAS:
        if any(c.startswith(p) for c in codigos for p in prefijos):
            return nombre
    return OTRA


def generar_reporte(
    scope: TenantScope,
    dias: int = 30,
    ticket_medio: float = 0.0,
    hasta: datetime | None = None,
) -> ReporteDeValor:
    fin = hasta or datetime.now()
    inicio = fin - timedelta(days=dias)

    filas = scope.all(
        scope.select(Message).where(
            Message.is_history.is_(False),
            Message.received_at >= inicio,
            Message.received_at <= fin,
        )
    )
    veredictos = [(m, m.verdict) for m in filas if m.verdict is not None]

    por_nivel = Counter(v.level for _, v in veredictos)
    alertas = [(m, v) for m, v in veredictos if v.level != RiskLevel.CLEAN]
    por_categoria = Counter(categoria_de(v) for _, v in alertas)
    por_casilla = Counter(m.mailbox for m, _ in alertas)

    graves = (RiskLevel.RISKY, RiskLevel.CRITICAL)
    fraude_pago = sum(
        1 for _, v in alertas if v.level in graves and categoria_de(v) == CATEGORIA_PAGO
    )

    ids = {m.id for m in filas}
    feedback = [f for f in scope.all(scope.select(Feedback)) if f.message_pk in ids]
    reportes = sum(1 for f in feedback if f.action == "reportar")
    confirmaciones = sum(1 for f in feedback if f.action == "legitimo")

    # Coincidencia: el usuario reporto algo que el motor habia senalado, o
    # confirmo como legitimo algo que el motor habia dejado limpio.
    nivel_de = {m.id: v.level for m, v in veredictos}
    juzgados = [
        f for f in feedback if f.action in ("reportar", "legitimo") and f.message_pk in nivel_de
    ]
    coincidencias = sum(
        1
        for f in juzgados
        if (f.action == "reportar") == (nivel_de[f.message_pk] != RiskLevel.CLEAN)
    )
    latencias = [v.total_latency_ms for _, v in veredictos if v.total_latency_ms]

    return ReporteDeValor(
        desde=inicio.date().isoformat(),
        hasta=fin.date().isoformat(),
        correos_analizados=len(veredictos),
        alertas_por_nivel={nivel: por_nivel.get(nivel, 0) for nivel in RiskLevel.ORDER},
        detecciones=len(alertas),
        detecciones_por_categoria=dict(por_categoria.most_common()),
        casillas_mas_atacadas=por_casilla.most_common(5),
        reportes_de_usuarios=reportes,
        confirmaciones_de_legitimidad=confirmaciones,
        coincidencia_motor_usuario=(coincidencias / len(juzgados)) if juzgados else None,
        latencia_mediana_ms=round(median(latencias), 1) if latencias else None,
        intentos_de_fraude_de_pago=fraude_pago,
        ticket_medio_declarado=ticket_medio,
        exposicion_evitada_estimada=round(fraude_pago * ticket_medio, 2),
    )


def como_markdown(reporte: ReporteDeValor, empresa: str) -> str:
    """Version legible para el decisor (la que se envia o imprime)."""
    lineas = [
        f"# Reporte de valor · {empresa}",
        "",
        f"Periodo: {reporte.desde} a {reporte.hasta}",
        "",
        f"- Correos analizados: **{reporte.correos_analizados}**",
        f"- Detecciones (sospechoso o superior): **{reporte.detecciones}**",
        "- Por nivel: " + ", ".join(f"{n}: {c}" for n, c in reporte.alertas_por_nivel.items()),
        "",
        "## Que se detecto",
        "",
    ]
    for nombre, cantidad in reporte.detecciones_por_categoria.items():
        lineas.append(f"- {nombre}: {cantidad}")
    lineas += ["", "## Casillas mas atacadas", ""]
    for casilla, cantidad in reporte.casillas_mas_atacadas:
        lineas.append(f"- {casilla}: {cantidad}")
    coincidencia = (
        f"{reporte.coincidencia_motor_usuario:.0%}"
        if reporte.coincidencia_motor_usuario is not None
        else "sin datos"
    )
    lineas += [
        "",
        "## Respuesta del equipo",
        "",
        f"- Reportes: {reporte.reportes_de_usuarios} · Confirmaciones de legitimidad: "
        f"{reporte.confirmaciones_de_legitimidad} · Coincidencia motor-usuario: {coincidencia}",
        "",
        "## Monto en juego",
        "",
        f"- Intentos de fraude de pago senalados: {reporte.intentos_de_fraude_de_pago}",
        f"- Exposicion evitada estimada: USD {reporte.exposicion_evitada_estimada:,.0f}",
        f"  ({reporte.formula_exposicion}; ticket declarado USD {reporte.ticket_medio_declarado:,.0f})",
    ]
    return "\n".join(lineas) + "\n"
