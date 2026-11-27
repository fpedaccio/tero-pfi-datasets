"""Carga, saneamiento y particion de SpaPhish.

Implementa la metodologia que declara la Seccion 4 del informe: deduplicacion por
hash, normalizacion del cuerpo, anonimizacion de PII, control de fuga entre
particiones y division estratificada 70/15/15, con analisis de sesgos.

Dos decisiones merecen justificarse, porque se apartan de lo que dice el informe
al pie de la letra y conviene poder defenderlas.

**Se entrena sobre texto anonimizado.** El informe pide usar "el mismo componente
que usara la plataforma en produccion" para anonimizar. La consecuencia, que hay
que hacer explicita, es que el modelo debe *entrenarse* sobre texto anonimizado:
en inferencia la capa 5 nunca ve un correo crudo, siempre ve marcadores. Entrenar
con texto original y servir con texto enmascarado seria un desajuste entre
entrenamiento y servicio, y el modelo aprenderia a apoyarse en formas -un CBU, un
correo, un nombre- que en produccion ya no existen. Ademas los marcadores son
informativos por si mismos: ``[CBU_1]`` le dice al modelo "aca habia una cuenta
bancaria", que es justo la senal que interesa.

**La fuga se controla por agrupamiento de casi-duplicados, no por remitente.** El
informe promete que ningun remitente ni hilo aparezca en mas de una particion.
SpaPhish no publica el remitente: sus columnas son hash, asunto, cuerpo y fecha.
Lo que si tiene, y en cantidad, son variantes de la misma campana -el mismo
correo con el enlace o el monto cambiado-. Si dos variantes caen en particiones
distintas, la prueba mide memorizacion y no generalizacion, que es exactamente el
problema que el control de fuga busca evitar. Entonces se agrupan los correos por
similitud de contenido y cada grupo entero va a una sola particion. Es la
adaptacion honesta del requisito al corpus disponible.
"""

from __future__ import annotations

import html
import logging
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from antiphishing.config import get_settings
from antiphishing.ml.lexicon import PERSUASION_DIMENSIONS
from antiphishing.preprocess.pii import PIIAnonymizer

logger = logging.getLogger(__name__)

CSV_SEPARATOR = ";"
LABEL_COLUMN = "Label"
TEXT_COLUMN = "text"
CLUSTER_COLUMN = "cluster"

ANNOTATORS = ("A", "B", "C")

# Similitud de coseno TF-IDF a partir de la cual dos correos se consideran
# variantes de la misma campana y deben caer en la misma particion.
#
# El valor se eligio con un criterio empirico y verificable: un grupo que
# contenga a la vez un correo de phishing y uno legitimo es, por definicion, un
# agrupamiento erroneo. Barriendo el umbral, 0,97 es el valor mas permisivo que
# no produce ningun grupo de clase mixta (0,95 produce 1; 0,88 produce 3). Se
# toma ese: agrupa todas las variantes que puede sin cometer errores
# demostrables. Con el umbral inicial de 0,85 habia tres grupos mixtos.
NEAR_DUPLICATE_THRESHOLD = 0.97

# Proporciones de la division estratificada declaradas en la Seccion 4.
SPLIT_RATIOS = (0.70, 0.15, 0.15)

_TAG_RE = re.compile(r"<[^>]{1,400}>")
_STYLE_RE = re.compile(r"<(script|style)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_WS_RE = re.compile(r"[ \t ]+")
_NEWLINES_RE = re.compile(r"\n{3,}")
_SOFT_HYPHEN = "­"


@dataclass
class SpaPhishSplit:
    """Las tres particiones mas el informe de sesgos."""

    train: pd.DataFrame
    val: pd.DataFrame
    test: pd.DataFrame
    report: dict = field(default_factory=dict)

    @property
    def sizes(self) -> tuple[int, int, int]:
        return (len(self.train), len(self.val), len(self.test))

    def texts_and_labels(self, part: str) -> tuple[list[str], np.ndarray]:
        frame = getattr(self, part)
        return frame[TEXT_COLUMN].tolist(), frame[LABEL_COLUMN].to_numpy()

    def persuasion_matrix(self, part: str) -> np.ndarray:
        frame = getattr(self, part)
        return frame[list(PERSUASION_DIMENSIONS)].to_numpy(dtype=float)


# --------------------------------------------------------------------------- #
# Carga y limpieza
# --------------------------------------------------------------------------- #


def default_csv_path() -> Path:
    """Ubica el corpus admitiendo variaciones del nombre publicado.

    El deposito lo publica como 'Spaphish dataset - DiB.csv', pero la
    capitalizacion y los espacios cambiaron entre versiones. Se busca por
    extension antes que por nombre exacto.
    """
    settings = get_settings()
    configured = settings.resolve(settings.spaphish_csv)
    if configured.exists():
        return configured

    raw_dir = settings.resolve(settings.data_dir / "raw")
    candidates = sorted(raw_dir.glob("*.csv")) if raw_dir.exists() else []
    if candidates:
        return max(candidates, key=lambda p: p.stat().st_size)
    return configured


def strip_html(text: str) -> str:
    """Quita etiquetas y entidades HTML, preservando el texto legible."""
    if not text:
        return ""
    without_blocks = _STYLE_RE.sub(" ", text)
    without_tags = _TAG_RE.sub(" ", without_blocks)
    unescaped = html.unescape(without_tags)
    return unescaped.replace(_SOFT_HYPHEN, "")


def normalize_body(text: str) -> str:
    """Normaliza codificacion y espacios sin alterar el contenido."""
    if not isinstance(text, str):
        return ""
    normalized = unicodedata.normalize("NFKC", strip_html(text))
    normalized = _WS_RE.sub(" ", normalized)
    normalized = _NEWLINES_RE.sub("\n\n", normalized)
    return normalized.strip()


def load_raw(path: Path | None = None) -> pd.DataFrame:
    """Lee el CSV publicado tal como viene."""
    csv_path = path or default_csv_path()
    if not csv_path.exists():
        raise FileNotFoundError(
            f"No se encontro el corpus en {csv_path}.\nDescargarlo con: make dataset"
        )
    frame = pd.read_csv(csv_path, sep=CSV_SEPARATOR, encoding="utf-8", low_memory=False)
    logger.info("SpaPhish: %s filas, %s columnas", len(frame), len(frame.columns))
    return frame


def annotator_agreement(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Acuerdo entre los tres anotadores, por dimension de persuasion.

    El informe califica a SpaPhish de alta confiabilidad por su anotacion
    triple con adjudicacion. Medir el acuerdo observado y el kappa de Fleiss
    convierte esa afirmacion en un dato del propio trabajo.
    """
    result: dict[str, dict[str, float]] = {}
    for dimension in PERSUASION_DIMENSIONS:
        columns = [f"{dimension}_{a}" for a in ANNOTATORS]
        if not all(c in frame.columns for c in columns):
            continue
        votes = frame[columns].apply(pd.to_numeric, errors="coerce").fillna(0).to_numpy()

        unanimous = float(np.mean((votes.sum(axis=1) == 0) | (votes.sum(axis=1) == 3)))

        # Kappa de Fleiss para tres calificadores y dos categorias.
        n_items, n_raters = votes.shape
        positives = votes.sum(axis=1)
        counts = np.stack([n_raters - positives, positives], axis=1)
        p_i = (np.sum(counts * (counts - 1), axis=1)) / (n_raters * (n_raters - 1))
        p_bar = float(np.mean(p_i))
        p_j = counts.sum(axis=0) / (n_items * n_raters)
        p_e = float(np.sum(p_j**2))
        kappa = (p_bar - p_e) / (1 - p_e) if p_e < 1 else 1.0

        result[dimension] = {
            "acuerdo_unanime": round(unanimous, 4),
            "kappa_fleiss": round(kappa, 4),
            "prevalencia_consenso": round(
                float(pd.to_numeric(frame[dimension], errors="coerce").fillna(0).mean()), 4
            ),
        }
    return result


def clean(frame: pd.DataFrame, anonymize: bool = True) -> tuple[pd.DataFrame, dict]:
    """Sanea el corpus y devuelve (limpio, trazas del saneamiento)."""
    trace: dict = {"filas_iniciales": int(len(frame))}

    work = frame.copy()
    work["subject_clean"] = work.get("subject", "").fillna("").map(normalize_body)
    work["body_clean"] = work["body"].fillna("").map(normalize_body)

    raw_text = (work["subject_clean"] + "\n\n" + work["body_clean"]).str.strip()

    # Deduplicacion por hash criptografico del mensaje normalizado.
    fingerprint = raw_text.map(lambda t: hash_text(t))
    before = len(work)
    keep = ~fingerprint.duplicated()
    work, raw_text = work[keep], raw_text[keep]
    trace["duplicados_exactos_removidos"] = int(before - len(work))

    # Se descartan los mensajes sin texto util.
    before = len(work)
    has_text = raw_text.str.len() >= 20
    work, raw_text = work[has_text], raw_text[has_text]
    trace["vacios_removidos"] = int(before - len(work))

    # Anonimizacion con el mismo componente que corre en produccion.
    if anonymize:
        anonymizer = PIIAnonymizer()
        results = [anonymizer.anonymize(t) for t in raw_text]
        work[TEXT_COLUMN] = [r.text for r in results]
        marker_totals: dict[str, int] = {}
        for result in results:
            for kind, count in result.counts.items():
                marker_totals[kind] = marker_totals.get(kind, 0) + int(count)
        trace["marcadores_pii"] = dict(sorted(marker_totals.items()))
        trace["mensajes_con_pii"] = int(sum(1 for r in results if r.has_pii))
    else:
        work[TEXT_COLUMN] = raw_text
        trace["marcadores_pii"] = {}
        trace["mensajes_con_pii"] = 0

    # El texto original se conserva aparte: sirve para inspeccionar casos, nunca
    # para entrenar.
    work["text_original"] = raw_text

    work[LABEL_COLUMN] = pd.to_numeric(work[LABEL_COLUMN], errors="coerce").fillna(0).astype(int)
    for dimension in PERSUASION_DIMENSIONS:
        if dimension in work.columns:
            work[dimension] = pd.to_numeric(work[dimension], errors="coerce").fillna(0).astype(int)
        else:
            work[dimension] = 0

    work["url_count"] = pd.to_numeric(work.get("url_count"), errors="coerce").fillna(0)
    work["attachments_count"] = pd.to_numeric(
        work.get("attachments_count"), errors="coerce"
    ).fillna(0)
    work["date_parsed"] = pd.to_datetime(work.get("date"), errors="coerce", dayfirst=True)

    trace["filas_finales"] = int(len(work))
    trace["phishing"] = int((work[LABEL_COLUMN] == 1).sum())
    trace["legitimos"] = int((work[LABEL_COLUMN] == 0).sum())
    return work.reset_index(drop=True), trace


def hash_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Control de fuga: agrupamiento de casi-duplicados
# --------------------------------------------------------------------------- #


def cluster_near_duplicates(
    texts: Sequence[str], threshold: float = NEAR_DUPLICATE_THRESHOLD
) -> np.ndarray:
    """Agrupa variantes de la misma campana. Devuelve el id de grupo por fila.

    Se vectoriza con TF-IDF de caracteres y se une por similitud de coseno con
    union-find. Los n-gramas de caracteres, y no de palabras, porque las
    variantes de una campana cambian palabras sueltas -un monto, un enlace- y la
    similitud a nivel de caracteres es mas estable frente a esos cambios.
    """
    from sklearn.feature_extraction.text import TfidfVectorizer

    count = len(texts)
    parent = list(range(count))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    if count > 1:
        vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(4, 5), min_df=2, max_features=60_000
        )
        matrix = vectorizer.fit_transform(texts)
        # Las filas quedan normalizadas, asi que el producto punto es el coseno.
        similarity = (matrix @ matrix.T).tocoo()
        for row, col, value in zip(similarity.row, similarity.col, similarity.data, strict=True):
            if row < col and value >= threshold:
                union(int(row), int(col))

    roots = np.array([find(i) for i in range(count)])
    # Se reindexan los grupos a 0..k-1 para que sean legibles.
    _, clusters = np.unique(roots, return_inverse=True)
    return clusters


def build_splits(
    frame: pd.DataFrame,
    seed: int | None = None,
    ratios: tuple[float, float, float] = SPLIT_RATIOS,
) -> SpaPhishSplit:
    """Divide en entrenamiento, validacion y prueba sin fuga entre particiones.

    Asigna **grupos completos** de casi-duplicados, no filas sueltas, y hace la
    asignacion codiciosa por deficit de cupo por clase para conservar la
    estratificacion.
    """
    settings = get_settings()
    rng = np.random.default_rng(seed if seed is not None else settings.random_seed)

    work = frame.copy()
    work[CLUSTER_COLUMN] = cluster_near_duplicates(work[TEXT_COLUMN].tolist())

    # Cada grupo se caracteriza por su tamano y su composicion de clases.
    groups: list[tuple[int, int, int]] = []
    for cluster_id, block in work.groupby(CLUSTER_COLUMN):
        positives = int((block[LABEL_COLUMN] == 1).sum())
        groups.append((int(cluster_id), len(block), positives))

    # Los grupos grandes primero: son los que mas pueden desbalancear si caen mal.
    order = sorted(groups, key=lambda g: (-g[1], g[0]))

    total = len(work)
    total_positive = int((work[LABEL_COLUMN] == 1).sum())
    total_negative = total - total_positive

    targets = {
        name: (ratio * total_positive, ratio * total_negative)
        for name, ratio in zip(("train", "val", "test"), ratios, strict=True)
    }
    assigned: dict[str, list[int]] = {"train": [], "val": [], "test": []}
    filled = {"train": [0.0, 0.0], "val": [0.0, 0.0], "test": [0.0, 0.0]}

    for cluster_id, size, positives in order:
        negatives = size - positives

        # ``positives`` y ``negatives`` se atan por argumento por defecto y no por
        # cierre. Aca da igual -la funcion se consume dentro de la misma
        # iteracion, antes de que las variables cambien- pero ligarlas explicita
        # el contrato y saca del camino la advertencia B023, que en otro contexto
        # senala un error real: una funcion definida en un bucle que se guarda y
        # se llama despues ve el ultimo valor de la variable, no el suyo.
        def fill_after(part: str, positives: int = positives, negatives: int = negatives) -> float:
            """Cuan lleno quedaria el cupo de la clase mas apretada.

            Se minimiza el maximo de los dos cocientes de ocupacion, uno por
            clase, en lugar de mirar el deficit total sumado. La version anterior
            sumaba ambos deficits y por lo tanto ignoraba la composicion del
            grupo: como las campanas grandes del corpus son casi todas de
            phishing, terminaban apiladas en la particion mas grande y train
            quedaba con 71 % de phishing mientras validacion y prueba tenian 10 %,
            sobre un corpus que esta al 52 %.
            """
            want_pos, want_neg = targets[part]
            have_pos, have_neg = filled[part]
            after_pos = (have_pos + positives) / want_pos if want_pos else 0.0
            after_neg = (have_neg + negatives) / want_neg if want_neg else 0.0
            return max(after_pos, after_neg)

        # Desempate aleatorio reproducible entre particiones igual de vacias.
        best = min(
            ("train", "val", "test"),
            key=lambda part: (fill_after(part), rng.random()),
        )
        assigned[best].append(cluster_id)
        filled[best][0] += positives
        filled[best][1] += negatives

    parts = {
        name: work[work[CLUSTER_COLUMN].isin(ids)].reset_index(drop=True)
        for name, ids in assigned.items()
    }

    split = SpaPhishSplit(train=parts["train"], val=parts["val"], test=parts["test"])
    split.report = bias_report(split, work)
    return split


# --------------------------------------------------------------------------- #
# Analisis de sesgos
# --------------------------------------------------------------------------- #


def bias_report(split: SpaPhishSplit, full: pd.DataFrame) -> dict:
    """Analisis de sesgos que la Seccion 4 del informe exige documentar.

    Cubre balance de clases, distribucion temporal, longitud del texto y
    presencia de enlaces y adjuntos por clase. El sesgo de dominio -que el modelo
    aprenda a reconocer la fuente del corpus en lugar del fenomeno- no se puede
    medir con un solo corpus, asi que se declara como limitacion: mitigarlo exige
    evaluar sobre el conjunto propio generado por el uso de la plataforma, que es
    lo que el informe planifica.
    """
    report: dict = {
        "particiones": {},
        "fuga": {},
        "temporal": {},
        "longitud": {},
        "estructura": {},
        "limitaciones": [
            "El sesgo de dominio no se puede estimar con un unico corpus: requiere "
            "evaluar sobre el conjunto propio de la plataforma en operacion.",
            "SpaPhish no publica el remitente, asi que el control de fuga se hace "
            "por agrupamiento de casi-duplicados y no por remitente ni por hilo.",
        ],
    }

    for name in ("train", "val", "test"):
        frame = getattr(split, name)
        size = len(frame)
        positives = int((frame[LABEL_COLUMN] == 1).sum())
        report["particiones"][name] = {
            "total": size,
            "phishing": positives,
            "legitimos": size - positives,
            "proporcion_phishing": round(positives / size, 4) if size else 0.0,
            "proporcion_del_corpus": round(size / len(full), 4) if len(full) else 0.0,
            "grupos": int(frame[CLUSTER_COLUMN].nunique()),
        }

    # Verificacion explicita: ningun grupo aparece en dos particiones.
    cluster_sets = {
        name: set(getattr(split, name)[CLUSTER_COLUMN].unique())
        for name in ("train", "val", "test")
    }
    overlaps = {
        f"{a}-{b}": len(cluster_sets[a] & cluster_sets[b])
        for a, b in (("train", "val"), ("train", "test"), ("val", "test"))
    }
    multi = int((full[CLUSTER_COLUMN].value_counts() > 1).sum())
    report["fuga"] = {
        "grupos_totales": int(full[CLUSTER_COLUMN].nunique()),
        "grupos_con_variantes": multi,
        "solapamiento_entre_particiones": overlaps,
        "sin_fuga": all(value == 0 for value in overlaps.values()),
    }

    if "date_parsed" in full.columns:
        for name in ("train", "val", "test"):
            dates = getattr(split, name)["date_parsed"].dropna()
            report["temporal"][name] = {
                "con_fecha": int(len(dates)),
                "desde": dates.min().date().isoformat() if len(dates) else None,
                "hasta": dates.max().date().isoformat() if len(dates) else None,
                "anio_mediano": int(dates.dt.year.median()) if len(dates) else None,
            }

    for label, name in ((0, "legitimos"), (1, "phishing")):
        subset = full[full[LABEL_COLUMN] == label]
        report["longitud"][name] = {
            "caracteres_mediana": int(subset[TEXT_COLUMN].str.len().median()),
            "caracteres_promedio": int(subset[TEXT_COLUMN].str.len().mean()),
        }
        report["estructura"][name] = {
            "enlaces_promedio": round(float(subset["url_count"].mean()), 2),
            "con_enlaces": round(float((subset["url_count"] > 0).mean()), 4),
            "adjuntos_promedio": round(float(subset["attachments_count"].mean()), 2),
            "con_adjuntos": round(float((subset["attachments_count"] > 0).mean()), 4),
        }

    report["acuerdo_anotadores"] = annotator_agreement(full)
    return report


def load_splits(
    path: Path | None = None, seed: int | None = None, anonymize: bool = True
) -> tuple[SpaPhishSplit, dict]:
    """Atajo de uso comun: carga, limpia y divide. Devuelve (particiones, trazas)."""
    raw = load_raw(path)
    cleaned, trace = clean(raw, anonymize=anonymize)
    split = build_splits(cleaned, seed=seed)
    return split, trace


def main() -> int:
    """Inspeccion del corpus por linea de comandos: ``python -m ...ml.dataset``."""
    import json

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    split, trace = load_splits()

    print("\n── saneamiento ──")
    print(json.dumps(trace, indent=2, ensure_ascii=False))
    print("\n── particiones y sesgos ──")
    print(json.dumps(split.report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
