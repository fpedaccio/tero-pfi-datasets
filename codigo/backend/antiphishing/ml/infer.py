"""Inferencia de la capa semantica, con cascada de respaldo.

Hay tres respaldos, del mas capaz al mas simple:

    beto      -> fine-tune de BETO multi-tarea (binario + persuasion)
    baseline  -> TF-IDF + regresion logistica
    lexicon   -> patrones en espanol de lexicon.py

La cascada no es una concesion: es un requisito de la demo. Torch pesa mas de
200 MB, el checkpoint puede no estar, MPS puede fallar en la maquina donde se
exponga. La capa 5 tiene que producir un juicio en cualquiera de esos escenarios,
y el resto del motor no debe enterarse de cual respaldo respondio. Lo unico que
cambia entre ellos es la **confianza** que declaran, y la fusion ya sabe
ponderar por confianza.

El backend efectivo queda registrado en cada veredicto, de modo que las metricas
del informe siempre digan con que se midio.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from antiphishing.config import Settings, get_settings
from antiphishing.ml.lexicon import (
    PERSUASION_DIMENSIONS,
    LexiconResult,
    analyze_text,
)

logger = logging.getLogger(__name__)

BACKEND_BETO = "beto"
BACKEND_BASELINE = "baseline"
BACKEND_LEXICON = "lexicon"


# Fiabilidad de cada respaldo como peso de fusion. No mide cuan seguro esta el
# modelo de *este* mensaje, sino cuanto merece pesar su opinion en general.
_BACKEND_RELIABILITY: Mapping[str, float] = {
    BACKEND_BETO: 0.90,
    BACKEND_BASELINE: 0.70,
    BACKEND_LEXICON: 0.45,
}

# Debajo de esta cantidad de caracteres hay poco texto sobre el que juzgar, y la
# fiabilidad se reduce proporcionalmente.
_MIN_TEXT_LENGTH = 120


@dataclass(frozen=True, slots=True)
class SemanticPrediction:
    """Salida de la capa semantica.

    Lleva **dos** medidas de certeza distintas, y confundirlas fue un error real
    de este proyecto que vale la pena dejar documentado.

    ``margin`` es la distancia a la frontera de decision, ``|p - 0.5| * 2``. Sirve
    para lo que el informe le pide: decidir si la confianza del modelo propio es
    baja y hay que pedir una segunda opinion a un modelo de lenguaje.

    ``reliability`` es cuanto debe pesar esta capa en la fusion. Depende del
    respaldo que respondio y de si habia texto suficiente, **no** del valor de la
    probabilidad. Usar el margen como peso de fusion silenciaba a la capa justo
    cuando decia algo interesante: con una probabilidad de 0,52 el margen es 0,04,
    de modo que un "probablemente sea fraude" se fundia como si la capa no
    hubiera opinado, y ataques reales quedaban por debajo del umbral.
    """

    phishing_prob: float
    margin: float
    reliability: float
    backend: str
    persuasion: Mapping[str, float] = field(default_factory=dict)
    lexicon: LexiconResult | None = None
    contrasted: bool = False
    contrast_note: str = ""

    @property
    def is_uncertain(self) -> bool:
        """El modelo esta cerca de la frontera: candidato a contraste externo."""
        return self.margin < 0.35


class SemanticBackend(Protocol):
    """Un respaldo de la capa semantica."""

    name: str

    def predict(self, text: str) -> tuple[float, Mapping[str, float]]:
        """Devuelve (probabilidad de phishing, dimensiones de persuasion)."""
        ...


class LexiconBackend:
    """Respaldo por patrones. Siempre disponible, nunca falla."""

    name = BACKEND_LEXICON

    def predict(self, text: str) -> tuple[float, Mapping[str, float]]:
        result = analyze_text(text)
        return result.phishing_score, result.persuasion


class BaselineBackend:
    """TF-IDF + regresion logistica entrenada sobre SpaPhish.

    Es la red de seguridad del proyecto: entrena en dos minutos en CPU y ademas
    aporta el punto de comparacion que el informe necesita para justificar el
    costo del transformer.
    """

    name = BACKEND_BASELINE

    def __init__(self, bundle) -> None:
        self._binary = bundle["binary"]
        self._persuasion = bundle.get("persuasion") or {}

    @classmethod
    def load(cls, path) -> BaselineBackend | None:
        try:
            import joblib

            bundle = joblib.load(path)
        except FileNotFoundError:
            logger.info("baseline: no hay checkpoint en %s", path)
            return None
        except Exception as exc:  # pragma: no cover - depende del entorno
            logger.warning("baseline: no se pudo cargar %s (%s)", path, exc)
            return None
        if "binary" not in bundle:
            logger.warning("baseline: el checkpoint no tiene el modelo binario")
            return None
        return cls(bundle)

    def predict(self, text: str) -> tuple[float, Mapping[str, float]]:
        probability = float(self._binary.predict_proba([text])[0][1])
        persuasion: dict[str, float] = {}
        for dimension, model in self._persuasion.items():
            try:
                persuasion[dimension] = float(model.predict_proba([text])[0][1])
            except Exception:  # pragma: no cover
                continue
        return probability, persuasion


class SemanticClassifier:
    """Punto unico de entrada a la capa semantica."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._backend: SemanticBackend = self._resolve_backend()
        self._contrast = None
        if self._settings.llm_contrast_enabled:
            self._contrast = _load_contrast(self._settings)

    # -- resolucion del respaldo ------------------------------------------ #

    def _resolve_backend(self) -> SemanticBackend:
        requested = self._settings.semantic_backend

        if requested in {BACKEND_BETO, "auto"}:
            backend = self._try_beto()
            if backend is not None:
                return backend
            if requested == BACKEND_BETO:
                logger.warning(
                    "se pidio el respaldo 'beto' pero no esta disponible; se sigue con la cascada"
                )

        if requested in {BACKEND_BASELINE, BACKEND_BETO, "auto"}:
            path = self._settings.resolve(self._settings.baseline_model_path)
            backend = BaselineBackend.load(path)
            if backend is not None:
                logger.info("capa 5: respaldo baseline cargado desde %s", path)
                return backend

        logger.info("capa 5: se usa el respaldo lexico")
        return LexiconBackend()

    def _try_beto(self) -> SemanticBackend | None:
        directory = self._settings.resolve(self._settings.beto_model_dir)
        if not directory.exists():
            return None
        try:
            # Import perezoso: torch es opcional y pesado. Si no esta instalado,
            # la cascada sigue de largo sin que nadie se entere.
            from antiphishing.ml.beto_backend import BetoBackend
        except ImportError as exc:
            logger.info("capa 5: torch/transformers no disponible (%s)", exc)
            return None
        try:
            backend = BetoBackend.load(directory)
        except Exception as exc:  # pragma: no cover - depende del entorno
            logger.warning("capa 5: no se pudo cargar BETO desde %s (%s)", directory, exc)
            return None
        if backend is not None:
            logger.info("capa 5: BETO cargado desde %s", directory)
        return backend

    # -- inferencia ------------------------------------------------------- #

    @property
    def backend_name(self) -> str:
        return self._backend.name

    def predict(self, text: str) -> SemanticPrediction:
        """Clasifica el texto (que debe llegar ya anonimizado)."""
        if not text or not text.strip():
            return SemanticPrediction(
                phishing_prob=0.0,
                margin=0.0,
                reliability=0.0,
                backend=self._backend.name,
                lexicon=analyze_text(""),
            )

        probability, persuasion = self._backend.predict(text)
        lexicon = analyze_text(text)

        # El lexico siempre se computa: aporta las expresiones concretas que
        # explican la deteccion, algo que la probabilidad de un modelo no da.
        if self._backend.name == BACKEND_LEXICON:
            merged_persuasion = dict(lexicon.persuasion)
        else:
            merged_persuasion = {
                dimension: max(
                    float(persuasion.get(dimension, 0.0)),
                    float(lexicon.persuasion.get(dimension, 0.0)),
                )
                for dimension in PERSUASION_DIMENSIONS
            }

        margin = abs(probability - 0.5) * 2.0
        reliability = _BACKEND_RELIABILITY.get(self._backend.name, 0.4)
        # Poco texto, menos base para juzgar.
        if len(text) < _MIN_TEXT_LENGTH:
            reliability *= 0.5 + 0.5 * (len(text) / _MIN_TEXT_LENGTH)

        prediction = SemanticPrediction(
            phishing_prob=float(probability),
            margin=float(margin),
            reliability=float(reliability),
            backend=self._backend.name,
            persuasion=merged_persuasion,
            lexicon=lexicon,
        )

        # Contraste con modelo de lenguaje remoto cuando el modelo propio quedo
        # cerca de la frontera. Solo viaja el texto anonimizado, nunca el original.
        if self._contrast is not None and margin < self._settings.semantic_confidence_floor:
            prediction = self._apply_contrast(prediction, text)

        return prediction

    def _apply_contrast(self, prediction: SemanticPrediction, text: str) -> SemanticPrediction:
        try:
            verdict = self._contrast.classify(text)
        except Exception as exc:  # pragma: no cover - depende de la red
            # Solo el tipo y el mensaje saneado de la excepcion. Registrar el
            # objeto completo imprimiria la URL con la clave de la API y el cuerpo
            # de la peticion con el texto del correo.
            logger.warning("contraste remoto no disponible: %s", type(exc).__name__)
            logger.debug("detalle del fallo de contraste: %s", str(exc)[:200])
            return prediction
        if verdict is None:
            return prediction

        # Se promedia en lugar de reemplazar: el contraste es una segunda
        # opinion, no una autoridad que anule al modelo propio.
        blended = (prediction.phishing_prob + verdict.phishing_prob) / 2.0
        return SemanticPrediction(
            phishing_prob=blended,
            margin=abs(blended - 0.5) * 2.0,
            # Haber consultado una segunda opinion aumenta cuanto se puede
            # confiar en la capa, sin llegar al nivel de un modelo propio
            # entrenado sobre el dominio.
            reliability=min(0.85, prediction.reliability + 0.2 * verdict.confidence),
            backend=prediction.backend,
            persuasion=prediction.persuasion,
            lexicon=prediction.lexicon,
            contrasted=True,
            contrast_note=verdict.rationale,
        )


def _load_contrast(settings: Settings):
    try:
        from antiphishing.ml.contrast import GeminiContrast

        return GeminiContrast(settings)
    except Exception as exc:  # pragma: no cover
        logger.warning("no se pudo inicializar el contraste LLM: %s", exc)
        return None


@lru_cache(maxsize=1)
def get_classifier() -> SemanticClassifier:
    """Clasificador compartido del proceso.

    Se cachea porque cargar BETO son varios segundos y la API lo necesita en
    cada request.
    """
    return SemanticClassifier()


def reset_classifier() -> None:
    """Fuerza la recarga. La usan los tests y el reentrenamiento."""
    get_classifier.cache_clear()
