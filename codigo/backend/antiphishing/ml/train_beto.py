"""Fine-tune de BETO multi-tarea sobre SpaPhish.

    make setup-beto && make train-beto

Corre en Apple Silicon con el backend MPS en unos quince minutos: 1.394 correos,
un codificador de 110 M de parametros, secuencias de 256 tokens y cuatro epocas.
No hace falta nube.

Decisiones de entrenamiento y su motivo:

**Se entrena sobre el texto anonimizado**, el mismo que la capa 5 vera en
produccion. Entrenar con el correo crudo y servir con marcadores seria un
desajuste entre entrenamiento y servicio; ver la justificacion extensa en
``dataset.py``.

**El umbral se calibra en validacion con techo de falsos positivos** y se aplica
a prueba sin volver a mirarla. La cifra de prueba es entonces una estimacion
honesta, no el mejor resultado de un barrido sobre el conjunto de prueba.

**Se guarda el mejor estado segun el F1 de validacion**, no el de la ultima
epoca. Con un corpus de este tamano el sobreajuste aparece rapido y la ultima
epoca casi nunca es la mejor.

**La perdida de persuasion pesa menos que la binaria** (0,4). La tarea principal
es detectar fraude; la persuasion es una tarea auxiliar que existe para
regularizar y para poder explicar. Con peso 1,0 las cinco dimensiones dominan el
gradiente y la tarea que importa se degrada.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
from dataclasses import dataclass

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


@dataclass
class TrainingArgs:
    epochs: int = 4
    batch_size: int = 16
    eval_batch_size: int = 32
    learning_rate: float = 2e-5
    weight_decay: float = 0.01
    warmup_ratio: float = 0.1
    max_length: int = 256
    persuasion_weight: float = 0.4
    max_grad_norm: float = 1.0
    seed: int = 42
    # Peso de la persuasion en el criterio de seleccion del mejor checkpoint.
    # Ver la nota extensa junto a ``_selection_score``.
    selection_persuasion_weight: float = 0.25
    # Techo del ``pos_weight`` de las dimensiones poco frecuentes. Sin techo, una
    # dimension con prevalencia del 8 % recibiria un peso de 11 y desestabilizaria
    # el gradiente de las demas.
    max_pos_weight: float = 8.0
    # Para pruebas rapidas del pipeline sin esperar el entrenamiento completo.
    limit_train: int | None = None


def _selection_score(binary_f1: float, persuasion_f1: float, weight: float) -> float:
    """Criterio para elegir el mejor checkpoint.

    Seleccionar solo por F1 binario resulto ser un error: el mejor F1 binario se
    alcanzo en la primera epoca, cuando las cabezas de persuasion todavia no
    habian aprendido nada (F1 macro 0,55 contra 0,69 en la cuarta). Al restaurar
    esa epoca se guardaba un modelo con buena deteccion y explicacion pobre.

    Y la explicacion no es un extra: la Seccion 3.3 del informe exige que cada
    alerta diga en lenguaje claro *por que* el mensaje es sospechoso, y eso se
    construye con las dimensiones de persuasion. Un modelo que detecta pero no
    explica incumple un requisito del producto.

    El peso de la persuasion es bajo (0,25) a proposito: la deteccion sigue siendo
    la tarea principal, y la persuasion solo debe decidir entre epocas con
    deteccion parecida.
    """
    return binary_f1 + weight * persuasion_f1


def _set_seed(seed: int) -> None:
    import random

    import torch

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.backends.mps.is_available():
        torch.mps.manual_seed(seed)


def _encode(tokenizer, texts: list[str], max_length: int):
    return tokenizer(
        texts,
        truncation=True,
        padding="max_length",
        max_length=max_length,
        return_tensors="pt",
    )


def _build_loader(tokenizer, texts, labels, persuasion, args, shuffle: bool, batch_size: int):
    import torch
    from torch.utils.data import DataLoader, TensorDataset

    encoded = _encode(tokenizer, texts, args.max_length)
    dataset = TensorDataset(
        encoded["input_ids"],
        encoded["attention_mask"],
        torch.tensor(np.asarray(labels), dtype=torch.float32),
        torch.tensor(np.asarray(persuasion), dtype=torch.float32),
    )
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle)


def _predict(model, loader, device):
    """Devuelve (probabilidad de phishing, probabilidades de persuasion)."""
    import torch

    model.eval()
    phishing: list[np.ndarray] = []
    persuasion: list[np.ndarray] = []

    with torch.no_grad():
        for input_ids, attention_mask, _, _ in loader:
            input_ids = input_ids.to(device)
            attention_mask = attention_mask.to(device)
            phishing_logit, persuasion_logits = model(input_ids, attention_mask)
            phishing.append(torch.sigmoid(phishing_logit).float().cpu().numpy())
            persuasion.append(torch.sigmoid(persuasion_logits).float().cpu().numpy())

    return np.concatenate(phishing), np.concatenate(persuasion)


def train(args: TrainingArgs | None = None) -> dict:
    """Entrena el modelo, guarda el mejor checkpoint y devuelve sus metricas."""
    import torch
    from torch import nn
    from torch.optim import AdamW
    from torch.optim.lr_scheduler import LambdaLR
    from transformers import AutoTokenizer

    from antiphishing.ml.beto_model import (
        BETO_CHECKPOINT,
        BetoConfig,
        BetoMultiTask,
        device_for_training,
    )

    args = args or TrainingArgs()
    settings = get_settings()
    _set_seed(args.seed)

    device = device_for_training()
    logger.info("dispositivo: %s", device)

    split, trace = load_splits(seed=args.seed)
    logger.info("particiones: entrenamiento=%s validacion=%s prueba=%s", *split.sizes)

    train_texts, train_labels = split.texts_and_labels("train")
    val_texts, val_labels = split.texts_and_labels("val")
    test_texts, test_labels = split.texts_and_labels("test")
    train_persuasion = split.persuasion_matrix("train")
    val_persuasion = split.persuasion_matrix("val")
    test_persuasion = split.persuasion_matrix("test")

    if args.limit_train:
        limit = args.limit_train
        train_texts, train_labels = train_texts[:limit], train_labels[:limit]
        train_persuasion = train_persuasion[:limit]
        logger.warning("entrenamiento recortado a %s ejemplos (modo prueba)", limit)

    tokenizer = AutoTokenizer.from_pretrained(BETO_CHECKPOINT)
    config = BetoConfig(
        max_length=args.max_length,
        num_persuasion=len(PERSUASION_DIMENSIONS),
        persuasion_labels=PERSUASION_DIMENSIONS,
    )
    model = BetoMultiTask(config).to(device)

    train_loader = _build_loader(
        tokenizer, train_texts, train_labels, train_persuasion, args, True, args.batch_size
    )
    val_loader = _build_loader(
        tokenizer, val_texts, val_labels, val_persuasion, args, False, args.eval_batch_size
    )
    test_loader = _build_loader(
        tokenizer, test_texts, test_labels, test_persuasion, args, False, args.eval_batch_size
    )

    # Sin decaimiento de peso sobre sesgos ni normalizaciones: es la practica
    # estandar para transformers y evita penalizar parametros que no lo requieren.
    decay_params, no_decay_params = [], []
    for name, param in model.named_parameters():
        if not param.requires_grad:
            continue
        if any(token in name for token in ("bias", "LayerNorm.weight", "layer_norm")):
            no_decay_params.append(param)
        else:
            decay_params.append(param)

    optimizer = AdamW(
        [
            {"params": decay_params, "weight_decay": args.weight_decay},
            {"params": no_decay_params, "weight_decay": 0.0},
        ],
        lr=args.learning_rate,
    )

    total_steps = max(1, len(train_loader) * args.epochs)
    warmup_steps = max(1, int(total_steps * args.warmup_ratio))

    def lr_lambda(step: int) -> float:
        """Calentamiento lineal y luego decaimiento lineal.

        Se implementa a mano en lugar de usar el planificador de transformers
        para no depender de la ubicacion de esa funcion, que cambio entre
        versiones mayores de la libreria.
        """
        if step < warmup_steps:
            return step / warmup_steps
        progress = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return max(0.0, 1.0 - progress)

    scheduler = LambdaLR(optimizer, lr_lambda)
    phishing_loss = nn.BCEWithLogitsLoss()

    # Las dimensiones de persuasion estan muy desbalanceadas entre si: autoridad
    # aparece en el 92 % del corpus y prueba social en el 8 %. Sin compensar, la
    # cabeza aprende a responder siempre "no" en las dimensiones raras y su F1 da
    # exactamente cero, que es lo que paso en la primera corrida con prueba
    # social. Se pondera cada dimension por su desbalance, con techo para no
    # desestabilizar el gradiente de las frecuentes.
    positive_rate = train_persuasion.mean(axis=0)
    pos_weight_values = np.clip(
        np.divide(
            1.0 - positive_rate,
            positive_rate,
            out=np.ones_like(positive_rate),
            where=positive_rate > 0,
        ),
        1.0,
        args.max_pos_weight,
    )
    logger.info(
        "pos_weight por dimension: %s",
        {
            d: round(float(w), 2)
            for d, w in zip(PERSUASION_DIMENSIONS, pos_weight_values, strict=True)
        },
    )
    persuasion_loss = nn.BCEWithLogitsLoss(
        pos_weight=torch.tensor(pos_weight_values, dtype=torch.float32).to(device)
    )

    started = time.perf_counter()
    history: list[dict] = []
    best_score = -1.0
    best_state: dict | None = None
    best_epoch = 0

    for epoch in range(1, args.epochs + 1):
        model.train()
        epoch_started = time.perf_counter()
        running = 0.0

        for step, batch in enumerate(train_loader, start=1):
            input_ids, attention_mask, labels, persuasion = (t.to(device) for t in batch)

            optimizer.zero_grad(set_to_none=True)
            phishing_logit, persuasion_logits = model(input_ids, attention_mask)
            loss = phishing_loss(phishing_logit, labels) + args.persuasion_weight * (
                persuasion_loss(persuasion_logits, persuasion)
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), args.max_grad_norm)
            optimizer.step()
            scheduler.step()

            running += float(loss.item())
            if step % 20 == 0:
                logger.info(
                    "  epoca %s  paso %s/%s  perdida %.4f",
                    epoch,
                    step,
                    len(train_loader),
                    running / step,
                )

        val_prob, val_persuasion_prob = _predict(model, val_loader, device)
        val_binary = binary_metrics(val_labels, val_prob)
        val_multi = multilabel_metrics(val_persuasion, val_persuasion_prob, PERSUASION_DIMENSIONS)

        score = _selection_score(
            val_binary.f1, val_multi.macro_f1, args.selection_persuasion_weight
        )
        entry = {
            "epoca": epoch,
            "perdida_entrenamiento": round(running / max(1, len(train_loader)), 4),
            "validacion_f1": round(val_binary.f1, 4),
            "validacion_auc": round(val_binary.roc_auc, 4),
            "validacion_fpr": round(val_binary.fpr, 4),
            "persuasion_f1_macro": round(val_multi.macro_f1, 4),
            "puntaje_de_seleccion": round(score, 4),
            "segundos": round(time.perf_counter() - epoch_started, 1),
        }
        history.append(entry)
        logger.info(
            "epoca %s: perdida=%.4f  F1 val=%.4f  AUC=%.4f  persuasion F1=%.4f  "
            "seleccion=%.4f  (%.0f s)",
            epoch,
            entry["perdida_entrenamiento"],
            val_binary.f1,
            val_binary.roc_auc,
            val_multi.macro_f1,
            score,
            entry["segundos"],
        )

        # Se conserva el mejor estado por el criterio combinado, no el ultimo ni
        # el de mejor F1 binario a secas.
        if score > best_score:
            best_score = score
            best_epoch = epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
        logger.info(
            "se restaura la epoca %s (mejor puntaje de seleccion: %.4f)",
            best_epoch,
            best_score,
        )

    # -- calibracion y evaluacion final ------------------------------------ #
    val_prob, val_persuasion_prob = _predict(model, val_loader, device)
    threshold, val_calibrated = calibrate_threshold(val_labels, val_prob)
    test_prob, test_persuasion_prob = _predict(model, test_loader, device)

    config.threshold = float(threshold)

    metrics = {
        "modelo": "beto_multitarea",
        "modelo_base": BETO_CHECKPOINT,
        "dispositivo": str(device),
        "hiperparametros": {
            "epocas": args.epochs,
            "lote": args.batch_size,
            "tasa_de_aprendizaje": args.learning_rate,
            "longitud_maxima": args.max_length,
            "peso_persuasion": args.persuasion_weight,
            "proporcion_calentamiento": args.warmup_ratio,
            "semilla": args.seed,
            "peso_persuasion_en_seleccion": args.selection_persuasion_weight,
            "pos_weight_por_dimension": {
                d: round(float(w), 3)
                for d, w in zip(PERSUASION_DIMENSIONS, pos_weight_values, strict=True)
            },
        },
        "criterio_de_seleccion": (
            "F1 binario de validacion + 0,25 x F1 macro de persuasion. Seleccionar "
            "solo por F1 binario elegia la primera epoca, cuando las cabezas de "
            "persuasion aun no habian aprendido, y la explicacion al usuario -que "
            "la Seccion 3.3 exige- se construye con esas dimensiones."
        ),
        "saneamiento": trace,
        "particiones": split.report["particiones"],
        "fuga": split.report["fuga"],
        "acuerdo_anotadores": split.report["acuerdo_anotadores"],
        "historial": history,
        "mejor_epoca": best_epoch,
        "umbral_calibrado": round(float(threshold), 4),
        "binario": {
            "validacion_umbral_05": binary_metrics(val_labels, val_prob).as_dict(),
            "validacion_calibrado": val_calibrated.as_dict(),
            "prueba_umbral_05": binary_metrics(test_labels, test_prob).as_dict(),
            "prueba_calibrado": binary_metrics(test_labels, test_prob, threshold).as_dict(),
        },
        "persuasion": {
            "validacion": multilabel_metrics(
                val_persuasion, val_persuasion_prob, PERSUASION_DIMENSIONS
            ).as_dict(),
            "prueba": multilabel_metrics(
                test_persuasion, test_persuasion_prob, PERSUASION_DIMENSIONS
            ).as_dict(),
        },
        "segundos_de_entrenamiento": round(time.perf_counter() - started, 1),
    }

    # -- persistencia ------------------------------------------------------ #
    destination = settings.resolve(settings.beto_model_dir)
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)

    from antiphishing.ml.beto_model import OWN_CONFIG_FILENAME

    torch.save(model.state_dict(), destination / "model.pt")
    (destination / OWN_CONFIG_FILENAME).write_text(
        json.dumps(config.as_dict(), indent=2, ensure_ascii=False)
    )
    # La configuracion del codificador se guarda tambien, con el nombre estandar
    # config.json, para que la inferencia pueda reconstruir la arquitectura desde
    # el disco sin salir a la red. Sin esto la demo necesitaba internet.
    model.encoder.config.save_pretrained(destination)
    tokenizer.save_pretrained(destination)
    (destination / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))

    metrics["checkpoint"] = str(destination)
    return metrics


def main() -> int:
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    parser = argparse.ArgumentParser(description="Fine-tune de BETO multi-tarea")
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--max-length", type=int, default=256)
    parser.add_argument(
        "--limit-train",
        type=int,
        default=None,
        help="Recorta el entrenamiento: sirve para probar el pipeline rapido",
    )
    parsed = parser.parse_args()

    metrics = train(
        TrainingArgs(
            epochs=parsed.epochs,
            batch_size=parsed.batch_size,
            learning_rate=parsed.lr,
            max_length=parsed.max_length,
            limit_train=parsed.limit_train,
        )
    )

    print("\n" + "═" * 70)
    print(" BETO multi-tarea — fine-tune sobre SpaPhish")
    print("═" * 70)
    print(f"  dispositivo: {metrics['dispositivo']}")
    print(f"  entrenado en {metrics['segundos_de_entrenamiento'] / 60:.1f} min")
    print(f"  mejor epoca: {metrics['mejor_epoca']}")
    print(f"  umbral calibrado: {metrics['umbral_calibrado']}")
    print("\n  binario:")
    for name, key in (
        ("validacion (0,5)", "validacion_umbral_05"),
        ("validacion (cal.)", "validacion_calibrado"),
        ("prueba (0,5)", "prueba_umbral_05"),
        ("prueba (cal.)", "prueba_calibrado"),
    ):
        m = metrics["binario"][key]
        print(
            f"    {name:<19} F1={m['f1']:.4f}  P={m['precision']:.4f}  "
            f"R={m['recall']:.4f}  AUC={m['roc_auc']:.4f}  "
            f"FPR={m['tasa_falsos_positivos']:.4f}"
        )

    print("\n  persuasion (prueba):")
    prueba = metrics["persuasion"]["prueba"]
    print(f"    F1 macro={prueba['f1_macro']:.4f}  micro={prueba['f1_micro']:.4f}")
    for dimension, values in prueba["por_dimension"].items():
        print(
            f"    {dimension:<36} F1={values['f1']:.3f} (prevalencia {values['prevalencia']:.2f})"
        )

    print(f"\n  checkpoint: {metrics['checkpoint']}")
    print("\n  Siguiente paso: make eval\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
