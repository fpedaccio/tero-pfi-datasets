"""Contraste del modelo semantico propio con un modelo de lenguaje de Google.

Cumple el objetivo especifico (iii) del informe: entrenar el modelo propio y
**contrastarlo** con Gemini como referencia comparativa. Corre sobre la misma
particion de prueba de SpaPhish que reporta ``make eval``, con el texto ya
anonimizado (es el unico que puede salir del perimetro) y mide tres cosas:

1. Metricas binarias de cada modelo contra la etiqueta de los anotadores.
2. Acuerdo entre ambos (proporcion y kappa de Cohen).
3. El caso de uso real del contraste: sobre los mensajes en que BETO queda cerca
   de la frontera (margen bajo), si la segunda opinion acierta mas que el modelo
   propio. Es lo que justifica, o no, pagar la llamada remota.

Uso:  AP_GEMINI_API_KEY=... uv run python -m antiphishing.eval.contraste_llm [--limite N]

Escribe docs/contraste_llm.md y docs/contraste_llm.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime

import numpy as np

from antiphishing.config import REPO_ROOT, get_settings
from antiphishing.ml.contrast import ContrastUnavailable, GeminiContrast
from antiphishing.ml.dataset import load_splits
from antiphishing.ml.infer import SemanticClassifier
from antiphishing.ml.metrics import binary_metrics


def _kappa(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a.astype(int), b.astype(int)
    po = float(np.mean(a == b))
    pe = float(np.mean(a) * np.mean(b) + (1 - np.mean(a)) * (1 - np.mean(b)))
    return 0.0 if pe == 1 else (po - pe) / (1 - pe)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limite", type=int, default=0, help="Usar solo N mensajes (0 = todos)")
    parser.add_argument("--pausa", type=float, default=4.5, help="Segundos entre llamadas")
    parser.add_argument(
        "--tiempo", type=float, default=0, help="Cortar las llamadas nuevas tras N segundos"
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    gemini = GeminiContrast(settings)  # falla con mensaje claro si falta la clave
    propio = SemanticClassifier(settings)

    split, _ = load_splits()
    textos, etiquetas = split.texts_and_labels("test")
    if args.limite:
        textos, etiquetas = textos[: args.limite], etiquetas[: args.limite]

    umbral = 0.5
    meta = REPO_ROOT / "models" / "beto-spaphish" / "antiphishing.json"
    if meta.exists():
        umbral = float(json.loads(meta.read_text()).get("threshold", 0.5))

    # Cache incremental: la corrida completa lleva minutos y la cuota gratuita
    # corta; repetir el comando retoma donde quedo sin volver a pagar llamadas.
    cache_path = REPO_ROOT / "docs" / "contraste_llm_cache.jsonl"
    cache: dict[str, float] = {}
    if cache_path.exists():
        for linea in cache_path.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                fila = json.loads(linea)
                cache[fila["h"]] = fila["p"]

    p_propio, margen, p_llm, ok = [], [], [], []
    inicio = time.monotonic()
    for i, texto in enumerate(textos):
        pred = propio.predict(texto)
        p_propio.append(pred.phishing_prob)
        margen.append(pred.margin)
        clave = hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]
        if clave in cache:
            p_llm.append(cache[clave])
            ok.append(True)
            continue
        if args.tiempo and time.monotonic() - inicio > args.tiempo:
            p_llm.append(np.nan)
            ok.append(False)
            continue
        try:
            veredicto = gemini.classify(texto)
        except ContrastUnavailable as exc:
            print(f"[{i}] sin respuesta: {exc}")
            veredicto = None
        p_llm.append(veredicto.phishing_prob if veredicto else np.nan)
        ok.append(veredicto is not None)
        if veredicto is not None:
            with cache_path.open("a", encoding="utf-8") as salida:
                salida.write(json.dumps({"h": clave, "p": veredicto.phishing_prob}) + "\n")
        time.sleep(args.pausa)

    y = np.asarray(etiquetas).astype(int)
    p_propio = np.asarray(p_propio)
    p_llm = np.asarray(p_llm)
    margen = np.asarray(margen)
    validos = np.asarray(ok)

    y_v, pp_v, pl_v, m_v = y[validos], p_propio[validos], p_llm[validos], margen[validos]
    pred_propio = (pp_v >= umbral).astype(int)
    pred_llm = (pl_v >= 0.5).astype(int)

    inciertos = m_v < settings.semantic_confidence_floor
    resultado = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "modelo_llm": settings.gemini_model,
        "mensajes": int(len(y)),
        "respuestas_validas": int(validos.sum()),
        "umbral_propio": umbral,
        "propio": binary_metrics(y_v, pp_v, umbral).as_dict(),
        "llm": binary_metrics(y_v, pl_v, 0.5).as_dict(),
        "acuerdo": float(np.mean(pred_propio == pred_llm)),
        "kappa": _kappa(pred_propio, pred_llm),
        "inciertos": {
            "cantidad": int(inciertos.sum()),
            "acierto_propio": float(np.mean(pred_propio[inciertos] == y_v[inciertos]))
            if inciertos.any()
            else None,
            "acierto_llm": float(np.mean(pred_llm[inciertos] == y_v[inciertos]))
            if inciertos.any()
            else None,
        },
    }

    destino = REPO_ROOT / "docs"
    (destino / "contraste_llm.json").write_text(json.dumps(resultado, indent=2, ensure_ascii=False))
    filas = []
    for nombre, clave in (("BETO propio", "propio"), (f"{settings.gemini_model}", "llm")):
        m = resultado[clave]
        filas.append(
            f"| {nombre} | {m['f1']:.4f} | {m['precision']:.4f} | {m['recall']:.4f} | {m['tasa_falsos_positivos']:.4f} |"
        )
    inc = resultado["inciertos"]
    md = "\n".join(
        [
            "# Contraste del modelo propio con un LLM de Google",
            "",
            f"- Fecha: {resultado['fecha']} · mensajes: {resultado['mensajes']} "
            f"(respuestas validas del LLM: {resultado['respuestas_validas']})",
            "- Particion de prueba de SpaPhish, texto anonimizado.",
            "",
            "| Modelo | F1 | Precision | Recall | FPR |",
            "|---|---|---|---|---|",
            *filas,
            "",
            f"Acuerdo entre ambos: {resultado['acuerdo']:.3f} (kappa de Cohen {resultado['kappa']:.3f}).",
            "",
            f"Casos inciertos para el modelo propio (margen < {settings.semantic_confidence_floor}): "
            f"{inc['cantidad']}; acierto propio {inc['acierto_propio']}, acierto LLM {inc['acierto_llm']}.",
            "",
        ]
    )
    (destino / "contraste_llm.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
