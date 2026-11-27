"""Contratos del motor multicapa.

Tres decisiones de diseno que vale la pena explicitar, porque el resto del
motor descansa en ellas:

1. Cada capa devuelve ``score`` **y** ``confidence``. Separarlos permite que un
   tenant recien conectado, sin historial, reporte "no se" en lugar de
   "todo limpio": la fusion pondera por confianza y la capa que no sabe no
   arrastra el puntaje. Sin esto, el dia de la demo (tenant nuevo, capas 1, 2 y
   4 sin datos) todo daria falsamente tranquilo.

2. Las capas nunca tocan la base de datos. Reciben un ``AnalysisContext`` con
   un ``TenantKnowledge``, que es un Protocol. El repositorio real lo
   implementa contra SQLite; los tests lo implementan con un objeto en memoria
   de veinte lineas.

3. Toda senal lleva su ``evidence`` en castellano ya redactada. La explicacion
   al usuario no se genera aparte: se compone de las senales que se activaron,
   asi no puede divergir de lo que el motor realmente midio.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import ClassVar, Protocol, runtime_checkable

from antiphishing.config import RiskLevel
from antiphishing.ingest.base import NormalizedEmail

# Nombres canonicos de las capas, tal como aparecen en la Figura 1 del informe.
LAYER_NAMES: Mapping[int, str] = {
    1: "Analisis conductual del remitente",
    2: "Grafo de relaciones remitente/destinatario",
    3: "Dominios homograficos",
    4: "Anomalias temporales",
    5: "Semantica de intencion",
}


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


@dataclass(frozen=True, slots=True)
class Signal:
    """Una observacion concreta que empuja el riesgo hacia arriba.

    ``weight`` es la contribucion de esta senal dentro de su capa (0..1);
    ``evidence`` es el texto que vera el usuario final; ``detail`` guarda los
    numeros crudos que sostienen la afirmacion, para el informe y la auditoria.
    """

    code: str
    weight: float
    evidence: str
    detail: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "weight", clamp(self.weight))


@dataclass(frozen=True, slots=True)
class LayerScore:
    """Resultado de una capa sobre un correo."""

    layer: int
    score: float
    confidence: float
    signals: tuple[Signal, ...] = ()
    latency_ms: float = 0.0
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "score", clamp(self.score))
        object.__setattr__(self, "confidence", clamp(self.confidence))

    @property
    def name(self) -> str:
        return LAYER_NAMES.get(self.layer, f"Capa {self.layer}")

    @property
    def triggered(self) -> bool:
        """La capa aporto algo: tiene senales y confianza no nula."""
        return bool(self.signals) and self.confidence > 0.0

    def top_signals(self, n: int = 3) -> tuple[Signal, ...]:
        return tuple(sorted(self.signals, key=lambda s: s.weight, reverse=True)[:n])

    def has(self, code: str) -> bool:
        return any(s.code == code for s in self.signals)

    def signal(self, code: str) -> Signal | None:
        return next((s for s in self.signals if s.code == code), None)

    @classmethod
    def unknown(cls, layer: int, note: str, latency_ms: float = 0.0) -> LayerScore:
        """La capa no pudo evaluar: confianza cero, no puntaje cero.

        Es la diferencia entre "no hay riesgo" y "no tengo con que juzgarlo".
        """
        return cls(layer=layer, score=0.0, confidence=0.0, latency_ms=latency_ms, note=note)

    def with_latency(self, latency_ms: float) -> LayerScore:
        return replace(self, latency_ms=latency_ms)

    def as_dict(self) -> dict[str, object]:
        return {
            "layer": self.layer,
            "name": self.name,
            "score": round(self.score, 4),
            "confidence": round(self.confidence, 4),
            "latency_ms": round(self.latency_ms, 2),
            "note": self.note,
            "signals": [
                {
                    "code": s.code,
                    "weight": round(s.weight, 4),
                    "evidence": s.evidence,
                    "detail": dict(s.detail),
                }
                for s in sorted(self.signals, key=lambda s: s.weight, reverse=True)
            ],
        }


@dataclass(frozen=True, slots=True)
class Boost:
    """Refuerzo por interaccion entre capas.

    La Seccion 3.2 del informe pide atender "la primera aparicion de una
    contraparte que solicita acciones sensibles". Eso no es una senal de la
    capa 2 ni de la capa 5: es el producto de las dos. Los boosts modelan
    exactamente esas combinaciones, que son las que caracterizan al BEC.
    """

    code: str
    amount: float
    evidence: str
    layers: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class EngineVerdict:
    """Veredicto compuesto sobre un correo."""

    risk: float  # 0..100
    level: str
    layers: tuple[LayerScore, ...]
    explanation: str = ""
    recommended_actions: tuple[str, ...] = ()
    boosts: tuple[Boost, ...] = ()
    total_latency_ms: float = 0.0

    @property
    def triggered_layers(self) -> tuple[int, ...]:
        return tuple(ls.layer for ls in self.layers if ls.triggered)

    @property
    def is_alert(self) -> bool:
        return self.level != RiskLevel.CLEAN

    def layer(self, number: int) -> LayerScore | None:
        return next((ls for ls in self.layers if ls.layer == number), None)

    def all_signals(self) -> tuple[Signal, ...]:
        return tuple(s for ls in self.layers for s in ls.signals)

    def as_dict(self) -> dict[str, object]:
        return {
            "risk": round(self.risk, 2),
            "level": self.level,
            "explanation": self.explanation,
            "recommended_actions": list(self.recommended_actions),
            "triggered_layers": list(self.triggered_layers),
            "total_latency_ms": round(self.total_latency_ms, 2),
            "layers": [ls.as_dict() for ls in self.layers],
            "boosts": [
                {
                    "code": b.code,
                    "amount": round(b.amount, 4),
                    "evidence": b.evidence,
                    "layers": list(b.layers),
                }
                for b in self.boosts
            ],
        }


# --------------------------------------------------------------------------- #
# Vistas del conocimiento del tenant que consumen las capas.
# Son dataclases planas, no entidades ORM: el motor no depende de la base.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SenderProfile:
    """Perfil estadistico historico de un remitente ante un tenant (capa 1)."""

    sender_email: str
    message_count: int
    first_seen: datetime
    last_seen: datetime
    # 24 posiciones: cantidad historica de envios por hora local.
    hour_histogram: tuple[int, ...] = tuple([0] * 24)
    mean_gap_hours: float = 0.0
    mailers: Mapping[str, int] = field(default_factory=dict)
    signature_shingles: frozenset[str] = frozenset()
    reply_to_domains: frozenset[str] = frozenset()
    display_names: frozenset[str] = frozenset()

    # Debajo de esta cantidad de correos el perfil no es estadisticamente util
    # y la capa 1 lo declara reduciendo su confianza. Es ClassVar: una
    # constante compartida, no un campo del constructor.
    MIN_HISTORY: ClassVar[int] = 5

    @property
    def is_established(self) -> bool:
        return self.message_count >= self.MIN_HISTORY

    @property
    def dominant_mailer(self) -> str | None:
        return max(self.mailers, key=self.mailers.__getitem__) if self.mailers else None


@dataclass(frozen=True, slots=True)
class Relationship:
    """Arista del grafo de comunicacion del tenant (capa 2)."""

    sender_email: str
    recipient_email: str
    message_count: int
    first_seen: datetime
    last_seen: datetime
    # Cuantas veces el destinatario le escribio al remitente (reciprocidad).
    reverse_count: int = 0
    # Vecinos en comun entre remitente y tenant: un proveedor real suele
    # escribirle a varias personas de la empresa; un impostor, a una sola.
    shared_neighbors: int = 0

    WEAK_LINK_THRESHOLD: ClassVar[int] = 3

    @property
    def is_first_contact(self) -> bool:
        return self.message_count <= 0

    @property
    def is_weak(self) -> bool:
        return self.message_count < self.WEAK_LINK_THRESHOLD

    @property
    def is_reciprocal(self) -> bool:
        return self.reverse_count > 0


@dataclass(frozen=True, slots=True)
class SenderFeedback:
    """Lo que las personas de la empresa ya dijeron sobre un remitente (RF-11).

    Es la memoria del circuito de retroalimentacion: cuantas veces alguien del
    tenant reporto correos de esta direccion y cuantas confirmo que eran
    legitimos. La capa 2 la consume como parte del contexto de la relacion.
    """

    reported: int = 0
    confirmed_legitimate: int = 0

    @property
    def is_reported(self) -> bool:
        return self.reported > 0 and self.reported >= self.confirmed_legitimate

    @property
    def is_confirmed(self) -> bool:
        return self.confirmed_legitimate > self.reported


@runtime_checkable
class TenantKnowledge(Protocol):
    """Todo lo que el motor necesita saber del tenant, y nada mas.

    El repositorio de SQLite lo implementa en produccion; los tests usan una
    version en memoria. Ese corte es lo que mantiene las capas testeables sin
    levantar base de datos.
    """

    tenant_id: str

    def sender_profile(self, sender_email: str) -> SenderProfile | None:
        """Perfil historico del remitente, o None si nunca escribio."""
        ...

    def relationship(self, sender_email: str, recipient_email: str) -> Relationship | None:
        """Arista del grafo, o None si nunca hubo contacto entre ambos."""
        ...

    def legitimate_domains(self) -> frozenset[str]:
        """Dominios propios del tenant."""
        ...

    def counterpart_domains(self) -> frozenset[str]:
        """Dominios de contrapartes frecuentes (proveedores, clientes, bancos)."""
        ...

    def known_sender_domains(self) -> frozenset[str]:
        """Todos los dominios que alguna vez le escribieron al tenant.

        Distinto de ``counterpart_domains``: incluye los de contacto unico. La
        capa 2 necesita separar "dominio nuevo" de "dominio poco frecuente".
        """
        ...

    def history_volume(self) -> int:
        """Cantidad de correos historicos del tenant.

        Calibra la confianza de las capas que dependen del contexto: un tenant
        recien conectado no tiene grafo ni patron horario, y las capas 2 y 4
        deben declararlo en lugar de inventar un juicio.
        """
        ...

    def known_display_names(self) -> Mapping[str, frozenset[str]]:
        """Nombre visible normalizado -> direcciones que lo usaron legitimamente.

        Es el insumo de la deteccion de display name spoofing.
        """
        ...

    def tenant_hour_histogram(self) -> Sequence[int]:
        """Histograma agregado de horas de recepcion del tenant (capa 4)."""
        ...

    def messages_from_sender_within(
        self, sender_email: str, before: datetime, window: timedelta
    ) -> int:
        """Cantidad de correos del remitente en la ventana previa (rafagas)."""
        ...

    def business_hours(self) -> tuple[int, int]:
        """Hora de apertura y cierre declaradas por el tenant."""
        ...

    # Extension opcional, fuera del protocolo para no romper implementaciones
    # existentes: ``sender_feedback(sender_email) -> SenderFeedback | None``. La
    # capa 2 la usa si existe (ver ``feedback_of``).


def feedback_of(
    knowledge: object, sender_email: str, mailbox: str | None = None
) -> SenderFeedback | None:
    """Retroalimentacion del tenant sobre un remitente, si el conocimiento la ofrece.

    `mailbox` es la casilla a la que llego este correo, y hace falta porque una
    confirmacion de legitimidad puede valer solo dentro de la casilla que la
    escribio. Se pasa como opcional y con `TypeError` atajado para no romper
    implementaciones de `TenantKnowledge` que todavia tengan la firma de un
    argumento: esta extension vive fuera del protocolo a proposito.
    """
    getter = getattr(knowledge, "sender_feedback", None)
    if not callable(getter):
        return None
    try:
        return getter(sender_email, mailbox)
    except TypeError:
        return getter(sender_email)


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    """Lo que se le pasa a cada capa junto con el correo."""

    knowledge: TenantKnowledge
    # Texto anonimizado que puede salir del perimetro (lo consume la capa 5).
    anonymized_text: str = ""
    # Marcadores de PII encontrados, p. ej. {"CBU": 1, "CUIT": 2}.
    pii_markers: Mapping[str, int] = field(default_factory=dict)

    @property
    def tenant_id(self) -> str:
        return self.knowledge.tenant_id


@runtime_checkable
class Layer(Protocol):
    """Una capa del motor. Interfaz deliberadamente minima."""

    number: int

    def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore: ...
