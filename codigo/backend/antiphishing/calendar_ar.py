"""Calendario laboral argentino.

Lo necesitan dos partes del sistema por razones distintas: la capa 4, para saber
que un correo llego un dia no laborable, y el generador sintetico, para ubicar
los escenarios en dias habiles reales. Tenerlo en un solo lugar evita que el
generador siembre un correo "de un martes normal" en un dia que la capa 4
considera feriado.

La lista de feriados es explicita y aproximada: cubre los nacionales de 2026 sin
los puentes turisticos ni el corrimiento de los trasladables. Se prefiere una
lista embebida a un servicio externo porque la demo tiene que funcionar sin red.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

# Feriados nacionales de Argentina 2026 (aproximado, sin puentes turisticos).
FERIADOS_AR: frozenset[date] = frozenset(
    {
        date(2026, 1, 1),  # Ano Nuevo
        date(2026, 2, 16),  # Carnaval
        date(2026, 2, 17),  # Carnaval
        date(2026, 3, 24),  # Dia de la Memoria
        date(2026, 4, 2),  # Malvinas
        date(2026, 4, 3),  # Viernes Santo
        date(2026, 5, 1),  # Dia del Trabajador
        date(2026, 5, 25),  # Revolucion de Mayo
        date(2026, 6, 17),  # Paso a la inmortalidad de Guemes
        date(2026, 6, 20),  # Belgrano
        date(2026, 7, 9),  # Independencia
        date(2026, 8, 17),  # San Martin
        date(2026, 10, 12),  # Diversidad Cultural
        date(2026, 11, 20),  # Soberania Nacional
        date(2026, 12, 8),  # Inmaculada Concepcion
        date(2026, 12, 25),  # Navidad
        # 2027, para que la demo no se rompa si se corre el ano que viene.
        date(2027, 1, 1),
        date(2027, 3, 24),
        date(2027, 4, 2),
        date(2027, 5, 1),
        date(2027, 5, 25),
        date(2027, 6, 20),
        date(2027, 7, 9),
        date(2027, 8, 17),
        date(2027, 10, 12),
        date(2027, 11, 20),
        date(2027, 12, 8),
        date(2027, 12, 25),
    }
)


def is_holiday(day: date) -> bool:
    return day in FERIADOS_AR


def is_weekend(day: date) -> bool:
    return day.weekday() >= 5


def is_business_day(day: date) -> bool:
    return not is_weekend(day) and not is_holiday(day)


def previous_business_day(day: date) -> date:
    """Dia habil inmediatamente anterior al dado."""
    cursor = day - timedelta(days=1)
    while not is_business_day(cursor):
        cursor -= timedelta(days=1)
    return cursor


def business_day_at_or_before(day: date) -> date:
    """El mismo dia si es habil; si no, el habil anterior."""
    cursor = day
    while not is_business_day(cursor):
        cursor -= timedelta(days=1)
    return cursor


def business_days_back(day: date, count: int) -> date:
    """Retrocede ``count`` dias habiles desde el habil de referencia."""
    cursor = business_day_at_or_before(day)
    for _ in range(max(0, count)):
        cursor = previous_business_day(cursor)
    return cursor


def resolve_business_stamp(reference: datetime, day_offset: int, hour: float) -> datetime:
    """Convierte (dias habiles hacia atras, hora local) en una fecha concreta.

    Se expresa asi, y no como "horas antes de ahora", porque una hora relativa
    depende del dia de la semana en que se corra el seed: un escenario pensado
    para "las 4 de la manana de un dia habil" terminaba cayendo un domingo, y
    entonces la capa 4 se activaba por el fin de semana en lugar de por la hora,
    que era lo que el escenario queria probar.

    El resultado siempre queda en el pasado respecto de ``reference``.
    """
    day = business_days_back(reference.date(), abs(day_offset))
    whole = int(hour)
    minute = int(round((hour - whole) * 60)) % 60
    stamp = datetime.combine(day, time(min(23, whole), minute))

    # Si la hora pedida de hoy todavia no ocurrio, se usa el dia habil anterior.
    while stamp > reference:
        day = previous_business_day(day)
        stamp = datetime.combine(day, time(min(23, whole), minute))

    return stamp
