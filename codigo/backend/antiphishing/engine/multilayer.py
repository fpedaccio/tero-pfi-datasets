"""El motor multicapa completo: corre las cinco capas y funde sus senales.

Es el componente que la Figura 1 del informe encierra en el recuadro "Motor de IA
multicapa". Su responsabilidad es acotada: correr las capas, medir cuanto tardo
cada una y entregar el veredicto fundido y explicado.

``enabled_layers`` esta desde el primer dia y no como agregado posterior, porque
es el mecanismo del **estudio de ablacion**: apagar una capa, volver a medir y ver
cuanto cae el F1 es lo que demuestra que las cinco capas aportan y que ninguna es
decorativa. Si la ablacion se hubiera pensado despues, habria requerido un camino
de codigo distinto del de produccion y ya no mediria lo mismo.

Una capa apagada no devuelve cero: devuelve confianza cero, y la fusion la excluye
del promedio. La diferencia es la que hace que la ablacion mida el aporte de la
capa y no el efecto de meter un cero en un promedio.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from antiphishing.config import Settings, get_settings
from antiphishing.engine.contracts import (
    AnalysisContext,
    EngineVerdict,
    LayerScore,
    TenantKnowledge,
)
from antiphishing.engine.explain import explain
from antiphishing.engine.fusion import SignalFusion
from antiphishing.engine.layer1_behavior import BehaviorLayer
from antiphishing.engine.layer2_graph import GraphLayer
from antiphishing.engine.layer3_homograph import HomographLayer
from antiphishing.engine.layer4_temporal import TemporalLayer
from antiphishing.engine.layer5_semantic import SemanticLayer
from antiphishing.ingest.base import NormalizedEmail
from antiphishing.ml.infer import SemanticClassifier

logger = logging.getLogger(__name__)

ALL_LAYERS: tuple[int, ...] = (1, 2, 3, 4, 5)
ENGINE_VERSION = "0.1.0"


class MultiLayerEngine:
    """Motor de deteccion de cinco capas con fusion ponderada por confianza."""

    def __init__(
        self,
        settings: Settings | None = None,
        classifier: SemanticClassifier | None = None,
        enabled_layers: Sequence[int] | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._enabled = tuple(enabled_layers) if enabled_layers is not None else ALL_LAYERS
        self._fusion = SignalFusion(self._settings)
        self._layers = {
            1: BehaviorLayer(),
            2: GraphLayer(),
            3: HomographLayer(),
            4: TemporalLayer(),
            5: SemanticLayer(classifier),
        }

    @property
    def enabled_layers(self) -> tuple[int, ...]:
        return self._enabled

    @property
    def semantic_backend(self) -> str:
        layer = self._layers[5]
        assert isinstance(layer, SemanticLayer)
        return layer.classifier.backend_name

    def evaluate(
        self,
        email: NormalizedEmail,
        knowledge: TenantKnowledge,
        anonymized_text: str = "",
        pii_counts: Mapping[str, int] | None = None,
        thresholds: tuple[float, float, float] | None = None,
    ) -> EngineVerdict:
        """Evalua un correo y devuelve el veredicto explicado."""
        # Sin texto anonimizado la capa 5 se abstiene. No hay respaldo al cuerpo
        # crudo: ese "or email.text_for_model" seria el unico camino por el que
        # texto sin anonimizar podria llegar a una inferencia, y fallaria en
        # silencio. Anonimizar es responsabilidad del llamador (el pipeline).
        ctx = AnalysisContext(
            knowledge=knowledge,
            anonymized_text=anonymized_text,
            pii_markers=dict(pii_counts or {}),
        )

        scores: list[LayerScore] = []
        for number in ALL_LAYERS:
            if number not in self._enabled:
                scores.append(LayerScore.unknown(number, note="Capa desactivada en esta corrida."))
                continue
            try:
                scores.append(self._layers[number].analyze(email, ctx))
            except Exception as exc:
                # Una capa que se cae no debe tumbar el veredicto: el motor
                # reporta que esa dimension quedo sin evaluar y sigue con las
                # demas. En una demo en vivo esto es la diferencia entre una
                # alerta incompleta y una pantalla de error.
                logger.exception("la capa %s fallo sobre %s", number, email.message_id)
                scores.append(
                    LayerScore.unknown(number, note=f"La capa fallo: {type(exc).__name__}.")
                )

        verdict = self._fusion.fuse(scores, thresholds)
        return explain(verdict)

    def with_layers(self, enabled: Sequence[int]) -> MultiLayerEngine:
        """Copia del motor con otro subconjunto de capas activo.

        Reutiliza el clasificador semantico ya cargado: en la ablacion se crean
        seis motores y volver a cargar BETO en cada uno costaria minutos.
        """
        semantic = self._layers[5]
        assert isinstance(semantic, SemanticLayer)
        return MultiLayerEngine(
            settings=self._settings,
            classifier=semantic.classifier,
            enabled_layers=enabled,
        )
