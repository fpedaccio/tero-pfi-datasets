"""Fusion de senales: del puntaje por capa al riesgo compuesto.

El informe describe la fusion inicial como "una combinacion lineal ponderada con
umbrales calibrados sobre el conjunto de validacion", con un meta-clasificador
entrenado como etapa posterior. Esto es esa combinacion lineal, con dos
agregados que la practica exigio:

**Ponderacion por confianza.** El promedio es

    riesgo = Σ wᵢ·sᵢ·cᵢ / Σ wᵢ·cᵢ

en lugar de Σ wᵢ·sᵢ. La diferencia importa el dia de la demo: un tenant recien
conectado no tiene historial, asi que las capas 1, 2 y 4 devuelven confianza
cero. Con la formula ingenua sus ceros entrarian al promedio y todo mensaje
quedaria en verde por falta de datos, que es el peor falso negativo posible.
Dividiendo por Σ wᵢ·cᵢ, una capa que no sabe simplemente no vota, y el riesgo se
calcula con las capas que si tienen algo que decir.

**Boosts de interaccion.** Hay combinaciones que valen mas que la suma de sus
partes. Un primer contacto es inocuo; un pedido de cambio de CBU es rutinario en
una PyME; los dos juntos son la firma del BEC. Una combinacion lineal pura no
puede expresar esa conjuncion, y modelarla como termino aparte -en vez de inflar
el peso de una capa- mantiene cada capa midiendo una sola dimension y deja la
interaccion visible y auditable en el veredicto.

Cada boost queda registrado con su nombre y su aporte, asi que el salto de
puntaje siempre es rastreable.
"""

from __future__ import annotations

from collections.abc import Sequence

from antiphishing.config import RiskLevel, Settings, get_settings
from antiphishing.engine.contracts import (
    Boost,
    EngineVerdict,
    LayerScore,
    clamp,
)
from antiphishing.engine.layer5_semantic import requests_sensitive_action


def _has(score: LayerScore | None, *codes: str) -> bool:
    if score is None:
        return False
    return any(score.has(code) for code in codes)


def _prefix(score: LayerScore | None, prefix: str) -> bool:
    if score is None:
        return False
    return any(s.code.startswith(prefix) for s in score.signals)


def compute_boosts(layers: Sequence[LayerScore]) -> tuple[Boost, ...]:
    """Detecta las combinaciones entre capas que caracterizan al BEC."""
    by_number = {ls.layer: ls for ls in layers}
    behavior = by_number.get(1)
    graph = by_number.get(2)
    homograph = by_number.get(3)
    temporal = by_number.get(4)
    semantic = by_number.get(5)

    sensitive = semantic is not None and requests_sensitive_action(semantic)
    boosts: list[Boost] = []

    # La combinacion que el informe senala explicitamente: primera aparicion de
    # una contraparte que solicita acciones sensibles.
    if sensitive and _prefix(graph, "GRAPH_FIRST_CONTACT"):
        boosts.append(
            Boost(
                code="FIRST_CONTACT_SENSITIVE_REQUEST",
                amount=0.18,
                evidence=(
                    "Es la primera vez que este remitente escribe a esta casilla y "
                    "ya pide una accion sensible sobre dinero o accesos."
                ),
                layers=(2, 5),
            )
        )

    # Dominio parecido a uno legitimo + pedido sensible: el fraude de proveedor.
    if sensitive and _prefix(homograph, "HOMOGRAPH_"):
        boosts.append(
            Boost(
                code="LOOKALIKE_DOMAIN_SENSITIVE_REQUEST",
                amount=0.22,
                evidence=(
                    "El dominio del remitente imita a uno conocido y el mensaje pide "
                    "cambiar datos de pago o entregar credenciales."
                ),
                layers=(3, 5),
            )
        )

    # Nombre visible suplantado + autoridad invocada: el BEC del gerente.
    if _has(homograph, "DISPLAY_NAME_SPOOF", "DISPLAY_NAME_SPOOF_PARTIAL") and _has(
        semantic, "SEMANTIC_INTENT_SUPLANTACION_AUTORIDAD"
    ):
        boosts.append(
            Boost(
                code="DISPLAY_NAME_SPOOF_WITH_AUTHORITY",
                amount=0.24,
                evidence=(
                    "El mensaje se hace pasar por una persona conocida de la empresa "
                    "y usa su jerarquia para pedir una accion."
                ),
                layers=(3, 5),
            )
        )

    # Desvio conductual + pedido sensible: la cuenta legitima comprometida.
    if sensitive and behavior is not None and behavior.score >= 0.5:
        boosts.append(
            Boost(
                code="BEHAVIOR_DEVIATION_SENSITIVE_REQUEST",
                amount=0.2,
                evidence=(
                    "El remitente es conocido pero se comporta distinto de lo "
                    "habitual, y en ese mismo mensaje pide una accion sensible: es el "
                    "patron de una cuenta tomada por un tercero."
                ),
                layers=(1, 5),
            )
        )

    # Urgencia + fuera de horario: la presion temporal que impide verificar.
    if (
        _has(semantic, "SEMANTIC_INTENT_URGENCIA_ARTIFICIAL")
        and temporal is not None
        and temporal.score >= 0.5
    ):
        boosts.append(
            Boost(
                code="URGENCY_OUTSIDE_HOURS",
                amount=0.12,
                evidence=(
                    "El mensaje exige una accion inmediata y llego en un momento en "
                    "que no hay nadie para verificarlo."
                ),
                layers=(4, 5),
            )
        )

    # Pedido de secreto + autoridad: el aislamiento deliberado de la victima.
    if _has(semantic, "SEMANTIC_INTENT_PEDIDO_SECRETO") and _has(
        semantic, "SEMANTIC_INTENT_SUPLANTACION_AUTORIDAD"
    ):
        boosts.append(
            Boost(
                code="SECRECY_WITH_AUTHORITY",
                amount=0.16,
                evidence=(
                    "Quien escribe invoca autoridad y al mismo tiempo pide que no se "
                    "consulte con nadie, lo que busca evitar cualquier verificacion."
                ),
                layers=(5,),
            )
        )

    return tuple(boosts)


class SignalFusion:
    """Combina los puntajes por capa en un riesgo compuesto de 0 a 100."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def weights(self) -> dict[int, float]:
        return self._settings.layer_weights

    def fuse(
        self,
        layers: Sequence[LayerScore],
        thresholds: tuple[float, float, float] | None = None,
    ) -> EngineVerdict:
        weights = self.weights
        numerator = 0.0
        denominator = 0.0

        for score in layers:
            weight = weights.get(score.layer, 0.0)
            effective = weight * score.confidence
            numerator += effective * score.score
            denominator += effective

        # Sin ninguna capa con confianza no hay veredicto posible. Se declara en
        # lugar de devolver "limpio", que seria afirmar algo que no se sabe.
        if denominator <= 0.0:
            return EngineVerdict(
                risk=0.0,
                level=RiskLevel.CLEAN,
                layers=tuple(layers),
                explanation=(
                    "No hay informacion suficiente para evaluar este mensaje: "
                    "ninguna capa del motor pudo pronunciarse."
                ),
                recommended_actions=("Revisar manualmente",),
                total_latency_ms=sum(ls.latency_ms for ls in layers),
            )

        base = numerator / denominator
        boosts = compute_boosts(layers)
        boosted = clamp(base + sum(b.amount for b in boosts))
        risk = round(boosted * 100.0, 2)

        return EngineVerdict(
            risk=risk,
            level=self.level_for(risk, thresholds),
            layers=tuple(layers),
            boosts=boosts,
            total_latency_ms=sum(ls.latency_ms for ls in layers),
        )

    def level_for(self, risk: float, thresholds: tuple[float, float, float] | None = None) -> str:
        """Traduce el riesgo numerico a nivel, segun los umbrales del tenant."""
        suspicious, risky, critical = thresholds or (
            self._settings.threshold_suspicious,
            self._settings.threshold_risky,
            self._settings.threshold_critical,
        )
        if risk >= critical:
            return RiskLevel.CRITICAL
        if risk >= risky:
            return RiskLevel.RISKY
        if risk >= suspicious:
            return RiskLevel.SUSPICIOUS
        return RiskLevel.CLEAN
