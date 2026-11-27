"""Tests del checkpoint de BETO.

Se saltean si no hay checkpoint entrenado, para que la suite pase en una maquina
recien clonada donde todavia no se corrio ``make train-beto``.

El test que importa es el de carga **sin red**: el guion de demo afirma que todo
corre local, y esa afirmacion se rompio una vez sin que nada fallara. La
inferencia resolvia la arquitectura del codificador por el identificador del
modelo en Hugging Face en lugar de leerla del disco, asi que necesitaba internet
aunque el checkpoint estuviera completo. En una exposicion sin wifi la capa 5
habria caido al respaldo lexico en silencio.
"""

from __future__ import annotations

import json

import pytest
from antiphishing.config import Settings, get_settings

torch = pytest.importorskip("torch", reason="torch no instalado (make setup-beto)")


def _checkpoint_dir():
    settings = get_settings()
    return settings.resolve(settings.beto_model_dir)


requiere_checkpoint = pytest.mark.skipif(
    not (_checkpoint_dir() / "model.pt").exists(),
    reason="no hay checkpoint de BETO (correr make train-beto)",
)


@requiere_checkpoint
def test_el_checkpoint_tiene_todos_los_archivos():
    """Faltando cualquiera de estos, la cascada cae al baseline en silencio."""
    from antiphishing.ml.beto_model import OWN_CONFIG_FILENAME

    directorio = _checkpoint_dir()
    for nombre in (OWN_CONFIG_FILENAME, "config.json", "model.pt", "tokenizer.json"):
        assert (directorio / nombre).exists(), f"falta {nombre} en el checkpoint"


@requiere_checkpoint
def test_la_configuracion_propia_no_ocupa_el_nombre_del_codificador():
    """Regresion: ``config.json`` lo reserva transformers para el codificador.

    Si la configuracion propia del proyecto ocupara ese nombre,
    ``AutoConfig.from_pretrained`` sobre el directorio leeria la configuracion
    equivocada y la reconstruccion de la arquitectura fallaria.
    """
    from antiphishing.ml.beto_model import OWN_CONFIG_FILENAME

    directorio = _checkpoint_dir()

    propia = json.loads((directorio / OWN_CONFIG_FILENAME).read_text())
    assert "persuasion_labels" in propia, "no parece la configuracion del proyecto"

    codificador = json.loads((directorio / "config.json").read_text())
    assert codificador.get("model_type") == "bert", (
        "config.json deberia ser la configuracion del codificador de transformers"
    )
    assert "hidden_size" in codificador


@requiere_checkpoint
def test_beto_carga_y_predice_sin_red(monkeypatch):
    """La propiedad que el guion de demo afirma: todo corre local.

    Se fuerza el modo desconectado de Hugging Face. Si la carga necesitara red,
    fallaria o caeria al respaldo, y las dos cosas hacen fallar este test.
    """
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")

    from antiphishing.ml.infer import SemanticClassifier

    clasificador = SemanticClassifier(Settings(semantic_backend="beto"))

    assert clasificador.backend_name == "beto", (
        "sin red la carga de BETO fallo y la cascada cayo a otro respaldo"
    )

    prediccion = clasificador.predict(
        "Necesito que transfieras [MONTO_1] al CBU [CBU_1] hoy mismo. "
        "No lo comentes con nadie del equipo, es confidencial."
    )
    assert 0.0 <= prediccion.phishing_prob <= 1.0
    assert prediccion.backend == "beto"
    # La fiabilidad de BETO debe ser la mas alta de la cascada.
    assert prediccion.reliability > 0.7


@requiere_checkpoint
def test_beto_emite_las_cinco_dimensiones_de_persuasion():
    """Son las que permiten explicar el mecanismo del engano, no solo puntuarlo."""
    from antiphishing.ml.infer import SemanticClassifier
    from antiphishing.ml.lexicon import PERSUASION_DIMENSIONS

    clasificador = SemanticClassifier(Settings(semantic_backend="beto"))
    prediccion = clasificador.predict(
        "Soy el gerente. Necesito que prepares una transferencia urgente hoy "
        "mismo y que no lo comentes con nadie del equipo."
    )

    for dimension in PERSUASION_DIMENSIONS:
        assert dimension in prediccion.persuasion, f"falta la dimension {dimension}"
        assert 0.0 <= prediccion.persuasion[dimension] <= 1.0


@requiere_checkpoint
def test_las_metricas_del_entrenamiento_quedaron_registradas():
    """Sin esto la tabla comparativa del informe no se puede reconstruir."""
    metricas = json.loads((_checkpoint_dir() / "metrics.json").read_text())

    assert metricas["modelo"] == "beto_multitarea"
    assert metricas["fuga"]["sin_fuga"] is True, "hubo fuga entre particiones"

    prueba = metricas["binario"]["prueba_calibrado"]
    assert prueba["f1"] > 0.85, f"F1 de prueba inesperadamente bajo: {prueba['f1']}"
    # El techo de falsos positivos que declara la calibracion.
    assert prueba["tasa_falsos_positivos"] <= 0.06

    # El umbral se calibro sobre validacion, no sobre prueba.
    assert "validacion_calibrado" in metricas["binario"]
    assert 0.0 < metricas["umbral_calibrado"] < 1.0
