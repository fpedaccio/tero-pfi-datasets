"""Metricas de clasificacion compartidas por el baseline, BETO y la evaluacion.

Estan en un modulo aparte para que las cifras que van al informe se calculen con
el mismo codigo en los tres lugares. Si cada entrenamiento computara su propio
F1, la tabla comparativa entre baseline y transformer podria estar comparando
definiciones distintas sin que nada lo advierta.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True, slots=True)
class BinaryMetrics:
    """Metricas de una clasificacion binaria a un umbral dado."""

    threshold: float
    accuracy: float
    precision: float
    recall: float
    f1: float
    roc_auc: float
    pr_auc: float
    fpr: float
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int
    support: int

    def as_dict(self) -> dict:
        return {
            "umbral": round(self.threshold, 4),
            "exactitud": round(self.accuracy, 4),
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "roc_auc": round(self.roc_auc, 4),
            "pr_auc": round(self.pr_auc, 4),
            "tasa_falsos_positivos": round(self.fpr, 4),
            "matriz_confusion": {
                "verdaderos_positivos": self.true_positives,
                "falsos_positivos": self.false_positives,
                "verdaderos_negativos": self.true_negatives,
                "falsos_negativos": self.false_negatives,
            },
            "total": self.support,
        }


def binary_metrics(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5) -> BinaryMetrics:
    """Metricas completas a partir de etiquetas y probabilidades."""
    from sklearn.metrics import average_precision_score, roc_auc_score

    y_true = np.asarray(y_true).astype(int)
    y_prob = np.asarray(y_prob, dtype=float)
    y_pred = (y_prob >= threshold).astype(int)

    tp = int(np.sum((y_pred == 1) & (y_true == 1)))
    fp = int(np.sum((y_pred == 1) & (y_true == 0)))
    tn = int(np.sum((y_pred == 0) & (y_true == 0)))
    fn = int(np.sum((y_pred == 0) & (y_true == 1)))

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    accuracy = (tp + tn) / len(y_true) if len(y_true) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0

    # Con una sola clase presente el AUC no esta definido; se reporta 0.5, que es
    # el valor del azar, antes que dejar que la excepcion corte la evaluacion.
    both_classes = len(np.unique(y_true)) > 1
    roc = float(roc_auc_score(y_true, y_prob)) if both_classes else 0.5
    pr = float(average_precision_score(y_true, y_prob)) if both_classes else 0.5

    return BinaryMetrics(
        threshold=threshold,
        accuracy=accuracy,
        precision=precision,
        recall=recall,
        f1=f1,
        roc_auc=roc,
        pr_auc=pr,
        fpr=fpr,
        true_positives=tp,
        false_positives=fp,
        true_negatives=tn,
        false_negatives=fn,
        support=int(len(y_true)),
    )


def calibrate_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    max_fpr: float = 0.05,
    grid: int = 199,
) -> tuple[float, BinaryMetrics]:
    """Busca el umbral que maximiza F1 sujeto a un techo de falsos positivos.

    La restriccion sobre la tasa de falsos positivos no es adorno: la
    Seccion 2.1.4 del informe critica a los metodos heuristicos precisamente por
    su alta tasa de falsos positivos, asi que fijar un techo y calibrar debajo de
    el es lo coherente con ese diagnostico. Un motor con recall perfecto que
    marca correo legitimo no lo usa nadie: en una PyME sin equipo de seguridad,
    la alerta que no se puede distinguir del ruido se ignora entera.

    Si ningun umbral cumple la restriccion, se devuelve el de menor FPR y queda
    registrado en las metricas para que la limitacion sea visible.
    """
    candidates = np.linspace(0.01, 0.99, grid)
    feasible: list[tuple[float, BinaryMetrics]] = []
    everything: list[tuple[float, BinaryMetrics]] = []

    for threshold in candidates:
        metrics = binary_metrics(y_true, y_prob, float(threshold))
        everything.append((float(threshold), metrics))
        if metrics.fpr <= max_fpr:
            feasible.append((float(threshold), metrics))

    if feasible:
        return max(feasible, key=lambda pair: (pair[1].f1, -pair[0]))
    return min(everything, key=lambda pair: (pair[1].fpr, -pair[1].f1))


@dataclass(frozen=True, slots=True)
class MultiLabelMetrics:
    """Metricas por dimension de persuasion, mas los promedios."""

    per_label: dict[str, dict] = field(default_factory=dict)
    macro_f1: float = 0.0
    micro_f1: float = 0.0

    def as_dict(self) -> dict:
        return {
            "por_dimension": self.per_label,
            "f1_macro": round(self.macro_f1, 4),
            "f1_micro": round(self.micro_f1, 4),
        }


def multilabel_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    labels: tuple[str, ...],
    threshold: float = 0.5,
) -> MultiLabelMetrics:
    """Metricas de la salida multi-etiqueta (las cinco dimensiones)."""
    y_true = np.asarray(y_true).astype(int)
    y_prob = np.asarray(y_prob, dtype=float)

    per_label: dict[str, dict] = {}
    f1_values: list[float] = []
    tp_total = fp_total = fn_total = 0

    for index, name in enumerate(labels):
        metrics = binary_metrics(y_true[:, index], y_prob[:, index], threshold)
        per_label[name] = metrics.as_dict()
        # La prevalencia contextualiza el F1: una dimension presente en el 92 %
        # de los casos tiene un F1 alto trivialmente.
        per_label[name]["prevalencia"] = round(float(np.mean(y_true[:, index])), 4)
        f1_values.append(metrics.f1)
        tp_total += metrics.true_positives
        fp_total += metrics.false_positives
        fn_total += metrics.false_negatives

    micro_precision = tp_total / (tp_total + fp_total) if (tp_total + fp_total) else 0.0
    micro_recall = tp_total / (tp_total + fn_total) if (tp_total + fn_total) else 0.0
    micro_f1 = (
        2 * micro_precision * micro_recall / (micro_precision + micro_recall)
        if (micro_precision + micro_recall)
        else 0.0
    )

    return MultiLabelMetrics(
        per_label=per_label,
        macro_f1=float(np.mean(f1_values)) if f1_values else 0.0,
        micro_f1=micro_f1,
    )
