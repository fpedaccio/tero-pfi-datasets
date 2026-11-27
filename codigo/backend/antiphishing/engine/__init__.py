"""Motor de deteccion multicapa.

Cada capa evalua una dimension independiente del mensaje y emite un
``LayerScore`` con su evidencia; el modulo de fusion los combina en un riesgo
compuesto y ``explain`` lo traduce a lenguaje claro. La correspondencia con la
Figura 1 del informe es directa:

    Capa 1 · Analisis conductual del remitente   -> layer1_behavior.py
    Capa 2 · Grafo de relaciones                 -> layer2_graph.py
    Capa 3 · Dominios homograficos               -> layer3_homograph.py
    Capa 4 · Anomalias temporales                -> layer4_temporal.py
    Capa 5 · Semantica de intencion              -> layer5_semantic.py
    Fusion de senales (puntaje + explicacion)    -> fusion.py + explain.py
"""

from antiphishing.engine.contracts import (
    AnalysisContext,
    EngineVerdict,
    Layer,
    LayerScore,
    Relationship,
    SenderProfile,
    Signal,
    TenantKnowledge,
)

__all__ = [
    "AnalysisContext",
    "EngineVerdict",
    "Layer",
    "LayerScore",
    "Relationship",
    "SenderProfile",
    "Signal",
    "TenantKnowledge",
]
