"""Capa 5 · Semantica de intencion.

Clasifica la intencion del texto -urgencia artificial, suplantacion de autoridad,
solicitud de cambio de datos bancarios o de pago- mediante el modelo propio en
espanol; cuando su confianza es baja, el texto **ya anonimizado** se somete a un
modelo de lenguaje de Google como segunda opinion (Seccion 3.2 del informe).

Esta capa es la unica que lee el contenido del mensaje, y por eso es la unica
sujeta a la garantia de privacidad: recibe ``ctx.anonymized_text``, no el cuerpo
original. Que la anonimizacion ocurra aguas arriba, en el preprocesamiento, y no
aca, es deliberado: asi no existe ningun camino de codigo por el que el texto
crudo llegue a una inferencia remota.

La capa emite dos cosas que el resto del motor usa distinto. La **probabilidad**
alimenta la fusion. Las **intenciones** alimentan los boosts de interaccion: que
el mensaje pida un cambio de CBU no es, por si solo, gran cosa -los proveedores
cambian de banco-, pero combinado con un primer contacto o un dominio parecido es
la firma del BEC.
"""

from __future__ import annotations

import time

from antiphishing.engine.contracts import AnalysisContext, LayerScore, Signal
from antiphishing.ingest.base import NormalizedEmail
from antiphishing.ml.infer import BACKEND_LEXICON, SemanticClassifier, get_classifier
from antiphishing.ml.lexicon import (
    INTENT_BANKING,
    INTENT_LABELS,
    PERSUASION_LABELS,
    derive_intents_from_persuasion,
)

LAYER = 5

# Probabilidad a partir de la cual se emite la senal de clasificacion.
_PHISHING_SIGNAL_FLOOR = 0.55
# Puntaje de intencion a partir del cual se la reporta como senal propia.
_INTENT_SIGNAL_FLOOR = 0.5
# Dimension de persuasion a partir de la cual se la menciona en la evidencia.
_PERSUASION_FLOOR = 0.6

# Riesgo por tipo de adjunto.
#
# La arquitectura del informe no tiene una capa para el vector de entrega, y los
# adjuntos son justamente eso. Se los evalua aca porque esta es la unica capa que
# examina el contenido del mensaje, y un adjunto es parte del contenido: la capa
# es, en rigor, de analisis de contenido, del que la intencion es la dimension
# dominante pero no la unica. Queda anotado en docs/arquitectura.md como
# candidata a sexta capa propia para la entrega del 75 %.
_ATTACHMENT_RISK: dict[str, tuple[float, str]] = {
    # Ofimatica con macros: el vehiculo clasico de la factura falsa.
    "xlsm": (0.72, "una planilla que puede ejecutar macros"),
    "xlsb": (0.68, "una planilla binaria que puede ejecutar macros"),
    "docm": (0.72, "un documento que puede ejecutar macros"),
    "pptm": (0.68, "una presentacion que puede ejecutar macros"),
    "dotm": (0.7, "una plantilla que puede ejecutar macros"),
    # Ejecutables y guiones.
    "exe": (0.9, "un programa ejecutable"),
    "scr": (0.9, "un ejecutable disfrazado de salvapantallas"),
    "bat": (0.85, "un archivo de comandos"),
    "cmd": (0.85, "un archivo de comandos"),
    "ps1": (0.85, "un guion de PowerShell"),
    "vbs": (0.85, "un guion de Visual Basic"),
    "js": (0.8, "un guion de JavaScript"),
    "jar": (0.8, "un ejecutable de Java"),
    "lnk": (0.8, "un acceso directo, que puede ejecutar comandos"),
    # Contenedores: ocultan el tipo real del archivo.
    "iso": (0.66, "una imagen de disco, que evade los controles de adjuntos"),
    "img": (0.66, "una imagen de disco, que evade los controles de adjuntos"),
    "zip": (0.34, "un archivo comprimido, cuyo contenido no se puede inspeccionar"),
    "rar": (0.38, "un archivo comprimido, cuyo contenido no se puede inspeccionar"),
    "7z": (0.38, "un archivo comprimido, cuyo contenido no se puede inspeccionar"),
    # Adjunto HTML: formulario de robo de credenciales sin enlace saliente.
    "html": (0.6, "una pagina web adjunta, tipica del robo de credenciales"),
    "htm": (0.6, "una pagina web adjunta, tipica del robo de credenciales"),
    "svg": (0.5, "un grafico que puede contener guiones"),
}


def _attachment_risk(email: NormalizedEmail) -> tuple[float, list[str], list[dict]]:
    """Riesgo del adjunto mas peligroso del mensaje."""
    worst = 0.0
    descriptions: list[str] = []
    detail: list[dict] = []
    for attachment in email.attachments:
        risk, description = _ATTACHMENT_RISK.get(attachment.extension, (0.0, ""))
        if risk <= 0.0:
            continue
        detail.append(
            {
                "archivo": attachment.filename,
                "extension": attachment.extension,
                "riesgo": risk,
            }
        )
        if risk > worst:
            worst = risk
            descriptions = [f"{attachment.filename} es {description}"]
        elif risk == worst:
            descriptions.append(f"{attachment.filename} es {description}")
    return worst, descriptions, detail


class SemanticLayer:
    """Capa 5: que pide el mensaje y con que resortes psicologicos lo pide."""

    number = LAYER

    def __init__(self, classifier: SemanticClassifier | None = None) -> None:
        # Se admite inyectar el clasificador para que los tests y la ablacion
        # puedan fijar un respaldo concreto sin depender del entorno.
        self._classifier = classifier

    @property
    def classifier(self) -> SemanticClassifier:
        if self._classifier is None:
            self._classifier = get_classifier()
        return self._classifier

    def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore:
        started = time.perf_counter()

        # Nunca se usa email.body_text: la capa lee lo anonimizado o nada.
        text = ctx.anonymized_text or ""
        if not text.strip():
            return LayerScore.unknown(
                LAYER,
                note="Sin texto para analizar.",
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        prediction = self.classifier.predict(text)
        lexicon = prediction.lexicon
        # La derivacion inversa de intenciones solo es valida si las dimensiones
        # de persuasion vienen de un modelo entrenado. Con el respaldo lexico se
        # derivaron de las propias intenciones, y volver a invertirlas seria
        # razonar en circulo.
        intents = derive_intents_from_persuasion(
            prediction.persuasion,
            lexicon.intents if lexicon else (),
            from_model=prediction.backend != BACKEND_LEXICON,
        )

        signals: list[Signal] = []

        # -- clasificacion global ------------------------------------------ #
        if prediction.phishing_prob >= _PHISHING_SIGNAL_FLOOR:
            persuasive = [
                PERSUASION_LABELS[dimension]
                for dimension, value in sorted(
                    prediction.persuasion.items(), key=lambda kv: kv[1], reverse=True
                )
                if value >= _PERSUASION_FLOOR and dimension in PERSUASION_LABELS
            ]
            evidence = (
                f"El texto del mensaje tiene la forma de un intento de fraude "
                f"(probabilidad {prediction.phishing_prob:.0%})."
            )
            if persuasive:
                evidence += f" Apela a: {', '.join(persuasive[:3]).lower()}."
            signals.append(
                Signal(
                    code="SEMANTIC_PHISHING_INTENT",
                    weight=prediction.phishing_prob,
                    evidence=evidence,
                    detail={
                        "probabilidad": round(prediction.phishing_prob, 4),
                        "respaldo": prediction.backend,
                        "persuasion": {k: round(v, 3) for k, v in prediction.persuasion.items()},
                        "contrastado_con_llm": prediction.contrasted,
                    },
                )
            )

        # -- intenciones concretas ----------------------------------------- #
        for match in intents:
            if match.score < _INTENT_SIGNAL_FLOOR:
                continue
            expressions = ", ".join(f'"{m}"' for m in match.matches[:3])
            evidence = f"{INTENT_LABELS.get(match.intent, match.intent)}."
            if expressions:
                evidence += f" Detectado por: {expressions}."
            signals.append(
                Signal(
                    code=f"SEMANTIC_INTENT_{match.intent.upper()}",
                    weight=match.score * _INTENT_WEIGHTS.get(match.intent, 0.4),
                    evidence=evidence,
                    detail={
                        "intencion": match.intent,
                        "puntaje": round(match.score, 3),
                        "expresiones": list(match.matches),
                    },
                )
            )

        # -- adjunto peligroso --------------------------------------------- #
        attachment_risk, descriptions, attachment_detail = _attachment_risk(email)
        if attachment_risk > 0.0:
            signals.append(
                Signal(
                    code="SEMANTIC_DANGEROUS_ATTACHMENT",
                    weight=attachment_risk,
                    evidence=(f"El mensaje trae un adjunto riesgoso: {descriptions[0]}."),
                    detail={"adjuntos": attachment_detail},
                )
            )

        # -- enlaces ------------------------------------------------------- #
        if lexicon and lexicon.urls:
            signals.append(
                Signal(
                    code="SEMANTIC_CONTAINS_LINKS",
                    weight=0.2,
                    evidence=(f"El mensaje incluye {len(lexicon.urls)} enlace(s) para hacer clic."),
                    detail={"enlaces": list(lexicon.urls)},
                )
            )

        note = ""
        if prediction.backend == "lexicon":
            note = (
                "Evaluado con el respaldo lexico: no hay modelo entrenado cargado, "
                "asi que la confianza de esta capa esta acotada."
            )
        elif prediction.contrasted:
            note = (
                "La confianza del modelo propio fue baja, asi que el texto "
                "anonimizado se contrasto con un modelo de lenguaje externo."
            )

        # El puntaje combina la probabilidad del modelo con el riesgo del adjunto,
        # que el modelo no ve porque no esta en el texto. Las intenciones NO se
        # suman: explican la probabilidad, no la vuelven a puntuar.
        score = 1.0 - (1.0 - prediction.phishing_prob) * (1.0 - attachment_risk)

        return LayerScore(
            layer=LAYER,
            score=score,
            # Se usa la fiabilidad del respaldo, no el margen respecto de la
            # frontera de decision: el margen mide otra cosa y como peso de
            # fusion silenciaba a la capa cuando su probabilidad rondaba 0,5.
            confidence=prediction.reliability,
            signals=tuple(signals),
            latency_ms=(time.perf_counter() - started) * 1000,
            note=note,
        )


# Peso de cada intencion como senal individual dentro de la capa.
_INTENT_WEIGHTS = {
    "cambio_datos_bancarios": 0.55,
    "pedido_credenciales": 0.6,
    "pedido_secreto": 0.58,
    "amenaza_consecuencia": 0.5,
    "suplantacion_autoridad": 0.48,
    "urgencia_artificial": 0.34,
}


def requests_sensitive_action(score: LayerScore) -> bool:
    """El mensaje pide algo que un fraude querria pedir.

    Lo consume la fusion para los boosts de interaccion: es la mitad semantica
    de "primera aparicion de una contraparte que solicita acciones sensibles".
    """
    sensitive = {
        f"SEMANTIC_INTENT_{name.upper()}" for name in (INTENT_BANKING, "pedido_credenciales")
    }
    return any(s.code in sensitive for s in score.signals)
