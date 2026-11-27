"""Baseline de la capa semantica: TF-IDF + regresion logistica.

Cumple dos funciones a la vez, y por eso vale la pena aunque el proyecto entrene
un transformer.

Es la **red de seguridad de la demo**: entrena en menos de dos minutos en CPU, no
necesita torch y produce un checkpoint que la cascada de ``ml/infer.py`` carga
sola si BETO no esta disponible. Si el fine-tune falla la noche anterior a la
exposicion, la capa 5 sigue teniendo un modelo propio entrenado sobre datos en
espanol.

Y es el **punto de comparacion** que el informe necesita. La Seccion 2.1.5
distingue entre el aprendizaje automatico clasico con atributos disenados a mano
y los modelos de lenguaje basados en transformers; tener las dos familias medidas
sobre la misma particion es lo que permite afirmar -o refutar- que el transformer
justifica su costo. Sin baseline, "BETO obtiene F1 de 0,9x" es un numero sin
referencia.

Se combinan atributos de palabras y de caracteres a proposito: los n-gramas de
caracteres capturan la morfologia y toleran los errores de tipeo y las variantes
que abundan en el correo fraudulento, donde el atacante deforma palabras para
evadir filtros por lista.
"""

from __future__ import annotations

import json
import logging
import time

import numpy as np

from antiphishing.config import get_settings
from antiphishing.ml.dataset import load_splits
from antiphishing.ml.lexicon import PERSUASION_DIMENSIONS
from antiphishing.ml.metrics import (
    binary_metrics,
    calibrate_threshold,
    multilabel_metrics,
)

logger = logging.getLogger(__name__)

# Prevalencia minima para entrenar una dimension de persuasion. Por debajo de
# esto no hay positivos suficientes y el modelo aprenderia a responder siempre lo
# mismo; se omite y se declara en las metricas.
MIN_DIMENSION_PREVALENCE = 0.03


def build_pipeline():
    """Pipeline de TF-IDF de palabras y de caracteres con regresion logistica."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    features = FeatureUnion(
        [
            (
                "palabras",
                TfidfVectorizer(
                    analyzer="word",
                    ngram_range=(1, 2),
                    min_df=2,
                    sublinear_tf=True,
                    max_features=60_000,
                    strip_accents="unicode",
                    lowercase=True,
                ),
            ),
            (
                "caracteres",
                TfidfVectorizer(
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    min_df=3,
                    sublinear_tf=True,
                    max_features=80_000,
                    lowercase=True,
                ),
            ),
        ]
    )

    return Pipeline(
        [
            ("caracteristicas", features),
            (
                "clasificador",
                LogisticRegression(
                    C=4.0,
                    max_iter=2000,
                    # El corpus esta casi balanceado, pero balancear los pesos
                    # protege la comparacion si el corpus propio de la plataforma
                    # llega con otra distribucion.
                    class_weight="balanced",
                    solver="liblinear",
                ),
            ),
        ]
    )


def train(seed: int | None = None) -> dict:
    """Entrena el baseline, lo guarda y devuelve sus metricas."""
    import joblib

    settings = get_settings()
    started = time.perf_counter()

    split, trace = load_splits(seed=seed)
    logger.info("particiones: entrenamiento=%s validacion=%s prueba=%s", *split.sizes)

    train_texts, train_labels = split.texts_and_labels("train")
    val_texts, val_labels = split.texts_and_labels("val")
    test_texts, test_labels = split.texts_and_labels("test")

    # -- modelo binario ---------------------------------------------------- #
    binary = build_pipeline()
    binary.fit(train_texts, train_labels)

    val_prob = binary.predict_proba(val_texts)[:, 1]
    test_prob = binary.predict_proba(test_texts)[:, 1]

    # El umbral se calibra sobre validacion y se aplica sin tocar a prueba, que
    # es la unica forma de que la cifra de prueba sea una estimacion honesta.
    threshold, val_calibrated = calibrate_threshold(val_labels, val_prob)
    logger.info(
        "umbral calibrado en validacion: %.3f (F1=%.4f, FPR=%.4f)",
        threshold,
        val_calibrated.f1,
        val_calibrated.fpr,
    )

    metrics: dict = {
        "modelo": "baseline_tfidf_logreg",
        "semilla": seed if seed is not None else settings.random_seed,
        "saneamiento": trace,
        "particiones": split.report["particiones"],
        "fuga": split.report["fuga"],
        "umbral_calibrado": round(threshold, 4),
        "binario": {
            "validacion_umbral_05": binary_metrics(val_labels, val_prob).as_dict(),
            "validacion_calibrado": val_calibrated.as_dict(),
            "prueba_umbral_05": binary_metrics(test_labels, test_prob).as_dict(),
            "prueba_calibrado": binary_metrics(test_labels, test_prob, threshold).as_dict(),
        },
    }

    # -- dimensiones de persuasion ----------------------------------------- #
    persuasion_models: dict[str, object] = {}
    omitted: list[str] = []
    val_matrix = split.persuasion_matrix("val")
    test_matrix = split.persuasion_matrix("test")
    val_predictions = np.zeros_like(val_matrix, dtype=float)
    test_predictions = np.zeros_like(test_matrix, dtype=float)

    for index, dimension in enumerate(PERSUASION_DIMENSIONS):
        y = split.train[dimension].to_numpy()
        prevalence = float(np.mean(y))
        if prevalence < MIN_DIMENSION_PREVALENCE or prevalence > 1 - MIN_DIMENSION_PREVALENCE:
            logger.info(
                "dimension %s omitida: prevalencia %.3f fuera del rango util",
                dimension,
                prevalence,
            )
            omitted.append(dimension)
            continue
        model = build_pipeline()
        model.fit(train_texts, y)
        persuasion_models[dimension] = model
        val_predictions[:, index] = model.predict_proba(val_texts)[:, 1]
        test_predictions[:, index] = model.predict_proba(test_texts)[:, 1]

    trained_labels = tuple(d for d in PERSUASION_DIMENSIONS if d in persuasion_models)
    trained_indices = [PERSUASION_DIMENSIONS.index(d) for d in trained_labels]

    metrics["persuasion"] = {
        "dimensiones_entrenadas": list(trained_labels),
        "dimensiones_omitidas": omitted,
        "validacion": multilabel_metrics(
            val_matrix[:, trained_indices],
            val_predictions[:, trained_indices],
            trained_labels,
        ).as_dict()
        if trained_labels
        else {},
        "prueba": multilabel_metrics(
            test_matrix[:, trained_indices],
            test_predictions[:, trained_indices],
            trained_labels,
        ).as_dict()
        if trained_labels
        else {},
    }

    # -- persistencia ------------------------------------------------------ #
    destination = settings.resolve(settings.baseline_model_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "binary": binary,
            "persuasion": persuasion_models,
            "threshold": threshold,
            "labels": list(trained_labels),
            "version": "0.1.0",
        },
        destination,
    )

    metrics["segundos_de_entrenamiento"] = round(time.perf_counter() - started, 1)
    metrics["checkpoint"] = str(destination)

    metrics_path = destination.with_suffix(".metrics.json")
    metrics_path.write_text(json.dumps(metrics, indent=2, ensure_ascii=False))

    return metrics


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    metrics = train()

    binary = metrics["binario"]
    print("\n" + "═" * 66)
    print(" Baseline TF-IDF + regresion logistica")
    print("═" * 66)
    print(f"  entrenado en {metrics['segundos_de_entrenamiento']} s")
    print(f"  umbral calibrado sobre validacion: {metrics['umbral_calibrado']}")

    for name, key in (
        ("validacion (0,5)", "validacion_umbral_05"),
        ("validacion (cal.)", "validacion_calibrado"),
        ("prueba (0,5)", "prueba_umbral_05"),
        ("prueba (cal.)", "prueba_calibrado"),
    ):
        m = binary[key]
        print(
            f"  {name:<19} F1={m['f1']:.4f}  P={m['precision']:.4f}  "
            f"R={m['recall']:.4f}  AUC={m['roc_auc']:.4f}  FPR={m['tasa_falsos_positivos']:.4f}"
        )

    persuasion = metrics["persuasion"]
    if persuasion.get("prueba"):
        print(
            f"\n  persuasion (prueba): F1 macro="
            f"{persuasion['prueba']['f1_macro']:.4f}  "
            f"micro={persuasion['prueba']['f1_micro']:.4f}"
        )
        for dimension, values in persuasion["prueba"]["por_dimension"].items():
            print(
                f"    {dimension:<36} F1={values['f1']:.3f} "
                f"(prevalencia {values['prevalencia']:.2f})"
            )
    if persuasion.get("dimensiones_omitidas"):
        print(f"  omitidas por prevalencia extrema: {persuasion['dimensiones_omitidas']}")

    print(f"\n  checkpoint: {metrics['checkpoint']}")
    print("\n  Siguiente paso: make train-beto\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
