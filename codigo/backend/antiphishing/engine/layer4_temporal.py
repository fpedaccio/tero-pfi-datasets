"""Capa 4 · Anomalias temporales.

Senala envios fuera del patron horario de la organizacion (Seccion 3.2 del
informe).

Conviene explicitar en que se diferencia de la capa 1, porque a primera vista
las dos miran relojes. La capa 1 compara al remitente **contra si mismo**: si
Rodolfo siempre escribe a las 9 y hoy escribio a las 3 de la manana, es un desvio
suyo. La capa 4 compara el mensaje **contra el ritmo del tenant**: hay horas en
las que en esta empresa no entra correo de nadie, haya o no perfil del remitente.
Son senales independientes y por eso viven en capas separadas: la primera exige
historial del remitente, la segunda funciona incluso con un remitente
desconocido, que es justamente el caso de la mayoria de los ataques.

Ademas de la hora, esta capa mira dos cosas que solo se ven en el tiempo: el
desfasaje entre la fecha que **declara** el remitente en el header y la de
recepcion real, y las rafagas de mensajes del mismo origen en pocos minutos.
"""

from __future__ import annotations

import time
from datetime import timedelta

from antiphishing.calendar_ar import is_holiday
from antiphishing.engine.contracts import AnalysisContext, LayerScore, Signal
from antiphishing.ingest.base import NormalizedEmail

LAYER = 4

_MIN_TENANT_HISTORY = 120
_UNIFORM_WINDOW_SHARE = 3 / 24

# Ventana y umbral para considerar que hay una rafaga.
_BURST_WINDOW = timedelta(minutes=45)
_BURST_THRESHOLD = 2

# Minutos de desfasaje entre el header Date y la recepcion a partir de los
# cuales se considera adulterado. Se toleran demoras normales de entrega.
_SKEW_TOLERANCE_MINUTES = 90.0


def _hours_outside(hour: int, opens: int, closes: int) -> int:
    """Cuantas horas fuera de la jornada esta este momento. 0 si esta dentro."""
    if opens <= hour < closes:
        return 0
    if hour < opens:
        return opens - hour
    return hour - closes + 1


def _temporal_confidence(history_volume: int) -> float:
    if history_volume <= 0:
        return 0.0
    return min(1.0, 0.25 + 0.75 * min(1.0, history_volume / _MIN_TENANT_HISTORY))


class TemporalLayer:
    """Capa 4: el mensaje llego en un momento en que aca no llega correo."""

    number = LAYER

    def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore:
        started = time.perf_counter()
        knowledge = ctx.knowledge
        history_volume = knowledge.history_volume()
        confidence = _temporal_confidence(history_volume)

        if confidence <= 0.0:
            return LayerScore.unknown(
                LAYER,
                note="El tenant todavia no tiene patron horario historico.",
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        signals: list[Signal] = []
        stamp = email.received_at
        hour = stamp.hour
        opens, closes = knowledge.business_hours()

        # -- hora inusual ------------------------------------------------- #
        # El horario declarado por el tenant y el histograma observado son dos
        # fuentes para el mismo hecho: que a esta hora aca no entra correo.
        # Se emitian como dos senales y se duplicaban entre si, inflando el
        # puntaje de cualquier correo de la tarde. Ahora es una sola senal que
        # toma la evidencia mas fuerte de las dos.
        histogram = list(knowledge.tenant_hour_histogram())
        total = sum(histogram)
        outside = _hours_outside(hour, opens, closes)

        schedule_weight = 0.0
        if outside > 0:
            schedule_weight = 0.26 + min(0.5, 0.085 * outside)

        histogram_weight = 0.0
        share = 0.0
        window = 0
        if total > 0:
            window = sum(histogram[(hour + delta) % 24] for delta in (-1, 0, 1))
            share = window / total
            anomaly = 1.0 - min(1.0, share / _UNIFORM_WINDOW_SHARE)
            if anomaly > 0.8:
                histogram_weight = min(0.62, anomaly * 0.62)

        weight = max(schedule_weight, histogram_weight)
        if weight > 0.0:
            if histogram_weight >= schedule_weight and total > 0:
                evidence = (
                    f"El correo llego a las {hour:02d}:{stamp.minute:02d}, y a esa hora "
                    f"la empresa practicamente no recibe correo: solo el "
                    f"{share * 100:.1f} % del historico."
                )
            else:
                evidence = (
                    f"El correo llego a las {hour:02d}:{stamp.minute:02d}, fuera del "
                    f"horario de trabajo de la empresa ({opens:02d} a {closes:02d} h)."
                )
            signals.append(
                Signal(
                    code="TEMPORAL_UNUSUAL_HOUR",
                    weight=weight,
                    evidence=evidence,
                    detail={
                        "hora": hour,
                        "apertura": opens,
                        "cierre": closes,
                        "horas_fuera_de_jornada": outside,
                        "proporcion_historica": round(share, 4),
                        "correos_en_ventana": window,
                        "historial_total": total,
                    },
                )
            )

        # -- fin de semana o feriado --------------------------------------- #
        day = stamp.date()
        if is_holiday(day):
            signals.append(
                Signal(
                    code="TEMPORAL_HOLIDAY",
                    weight=0.42,
                    evidence=f"El correo llego un feriado ({day.isoformat()}).",
                    detail={"fecha": day.isoformat()},
                )
            )
        elif day.weekday() >= 5:
            nombre = "sabado" if day.weekday() == 5 else "domingo"
            signals.append(
                Signal(
                    code="TEMPORAL_WEEKEND",
                    weight=0.34,
                    evidence=f"El correo llego un {nombre}, fuera de la semana laboral.",
                    detail={"fecha": day.isoformat(), "dia_semana": day.weekday()},
                )
            )

        # -- desfasaje del header Date ------------------------------------- #
        skew_minutes = (email.received_at - email.sent_at).total_seconds() / 60.0
        if abs(skew_minutes) > _SKEW_TOLERANCE_MINUTES:
            signals.append(
                Signal(
                    code="TEMPORAL_DATE_HEADER_SKEW",
                    weight=min(0.7, 0.35 + abs(skew_minutes) / 1200.0),
                    evidence=(
                        f"La fecha que declara el remitente y la de recepcion real "
                        f"difieren en {abs(skew_minutes) / 60:.1f} horas, lo que sugiere "
                        f"que el encabezado fue manipulado."
                    ),
                    detail={
                        "declarada": email.sent_at.isoformat(timespec="minutes"),
                        "recibida": email.received_at.isoformat(timespec="minutes"),
                        "desfasaje_minutos": round(skew_minutes, 1),
                    },
                )
            )

        # -- rafaga del mismo remitente ------------------------------------ #
        previous = knowledge.messages_from_sender_within(
            email.sender.email, email.received_at, _BURST_WINDOW
        )
        if previous >= _BURST_THRESHOLD:
            signals.append(
                Signal(
                    code="TEMPORAL_SENDER_BURST",
                    weight=min(0.75, 0.4 + 0.12 * previous),
                    evidence=(
                        f"Es el mensaje numero {previous + 1} de este remitente en menos "
                        f"de {int(_BURST_WINDOW.total_seconds() // 60)} minutos, un patron "
                        f"de insistencia tipico de la presion por urgencia."
                    ),
                    detail={
                        "mensajes_previos": previous,
                        "ventana_minutos": int(_BURST_WINDOW.total_seconds() // 60),
                    },
                )
            )

        note = (
            ""
            if history_volume >= _MIN_TENANT_HISTORY
            else f"Patron horario con historial limitado ({history_volume} correos)."
        )
        return LayerScore(
            layer=LAYER,
            score=_combine(signals),
            confidence=confidence,
            signals=tuple(signals),
            latency_ms=(time.perf_counter() - started) * 1000,
            note=note,
        )


def _combine(signals: list[Signal]) -> float:
    if not signals:
        return 0.0
    product = 1.0
    for signal in signals:
        product *= 1.0 - signal.weight
    return 1.0 - product
