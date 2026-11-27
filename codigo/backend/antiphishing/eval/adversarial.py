"""Ensayo de evasion: cuantas detecciones se mantienen bajo perturbaciones.

    uv run python -m antiphishing.eval.adversarial   ->  docs/adversario.json

Responde al pedido del feedback del 50 % de probar el prototipo contra tecnicas
de evasion (texto ofuscado, URLs ofuscadas, imagenes con texto). Mide dos cosas:

1. **Capa semantica sola (BETO) sobre SpaPhish.** Los phishing de la particion de
   prueba, perturbados con cada tecnica de ``perturbaciones.py``, contra el umbral
   calibrado. El bloque ``normalizada`` repite la medicion pasando el texto por
   ``normalizar_texto`` despues de la perturbacion, que es la defensa propuesta.

2. **Motor completo sobre los ataques del buzon sintetico.** Cada ataque se
   reconstruye desde su fila, se le perturba el cuerpo y se evalua con
   ``AnalysisPipeline.evaluate_email``: el mismo camino que el analisis en vivo,
   que anonimiza y evalua sin persistir.

No cambia nada del producto: usa el modelo y el motor tal como estan, no toca
umbrales y abre la base en modo de solo lectura (``PRAGMA query_only``), de modo
que cualquier escritura accidental falla en lugar de guardarse.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select, text

from antiphishing.config import REPO_ROOT, get_settings
from antiphishing.db import session_scope
from antiphishing.engine.multilayer import MultiLayerEngine
from antiphishing.eval.evaluate import ALERT_LEVELS, FLAG_LEVELS
from antiphishing.eval.normalizacion import normalizar_texto
from antiphishing.eval.perturbaciones import PERTURBACIONES
from antiphishing.ingest.base import Attachment, NormalizedEmail
from antiphishing.ml.dataset import load_splits
from antiphishing.ml.infer import BACKEND_BETO, SemanticClassifier
from antiphishing.models_db import Message, Tenant
from antiphishing.persistence import message_row_to_normalized
from antiphishing.pipeline import AnalysisPipeline
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)

# Perturbaciones sobre las que se mide el efecto de la normalizacion defensiva.
NORMALIZABLES = ("ancho_cero", "homoglifos", "combinada")


def cargar_clasificador() -> SemanticClassifier:
    """BETO, sin contraste remoto: el ensayo es local y reproducible."""
    settings = get_settings().model_copy(update={"llm_contrast_enabled": False})
    clf = SemanticClassifier(settings)
    if clf.backend_name != BACKEND_BETO:
        raise RuntimeError(
            f"El ensayo mide BETO, pero se cargo el respaldo '{clf.backend_name}'. "
            "Verificar models/beto-spaphish y 'make setup-beto'."
        )
    return clf


def ensayo_semantico(clf: SemanticClassifier) -> dict:
    meta = REPO_ROOT / "models" / "beto-spaphish" / "antiphishing.json"
    umbral = float(json.loads(meta.read_text())["threshold"])
    split, _ = load_splits()
    textos, etiquetas = split.texts_and_labels("test")
    valores = {int(y) for y in etiquetas}
    if not valores <= {0, 1}:
        raise RuntimeError(f"Etiquetas inesperadas en la particion de prueba: {valores}")
    phishing = [t for t, y in zip(textos, etiquetas, strict=True) if int(y) == 1]

    def detecta(texto: str) -> bool:
        return clf.predict(texto).phishing_prob >= umbral

    filas = {"original": sum(detecta(t) for t in phishing)}
    modificados = {}
    for clave, fn in PERTURBACIONES.items():
        logger.info("semantica: %s", clave)
        perturbados = [fn(t) for t in phishing]
        modificados[clave] = sum(p != t for p, t in zip(perturbados, phishing, strict=True))
        # Una perturbacion que no cambio ningun texto no mide nada: el informe
        # la muestra como "--".
        if modificados[clave]:
            filas[clave] = sum(detecta(p) for p in perturbados)

    normalizada = {"original": sum(detecta(normalizar_texto(t)) for t in phishing)}
    for clave in NORMALIZABLES:
        fn = PERTURBACIONES[clave]
        normalizada[clave] = sum(detecta(normalizar_texto(fn(t))) for t in phishing)

    return {
        "umbral": umbral,
        "total": len(phishing),
        "filas": filas,
        "normalizada": normalizada,
        "modificados": modificados,
    }


def _con_cuerpo(cuerpo: Callable[[str], str]) -> Callable[[NormalizedEmail], NormalizedEmail]:
    return lambda e: dataclasses.replace(e, body_text=cuerpo(e.body_text))


def _sin_texto(cuerpo: str, adjunto: Attachment) -> Callable[[NormalizedEmail], NormalizedEmail]:
    """El pedido viaja en una imagen o un adjunto: el motor solo ve un cuerpo neutro."""
    return lambda e: dataclasses.replace(
        e, body_text=cuerpo, attachments=e.attachments + (adjunto,)
    )


def ensayo_motor(clf: SemanticClassifier) -> dict:
    with session_scope() as session:
        session.execute(text("PRAGMA query_only = ON"))
        engine = MultiLayerEngine(classifier=clf)
        ataques: list[tuple[AnalysisPipeline, NormalizedEmail]] = []
        tenant_ids = session.execute(select(Tenant.id).order_by(Tenant.id)).scalars().all()
        for tenant_id in tenant_ids:
            scope = TenantScope(session, tenant_id)
            pipeline = AnalysisPipeline(scope, engine=engine)
            filas_db = scope.all(
                scope.select(Message)
                .where(Message.is_history.is_(False), Message.ground_truth == "phishing")
                .order_by(Message.received_at)
            )
            ataques += [(pipeline, message_row_to_normalized(r)) for r in filas_db]

        def contar(transformar: Callable[[NormalizedEmail], NormalizedEmail]) -> dict:
            senalizados = alertados = 0
            for pipeline, email in ataques:
                veredicto = pipeline.evaluate_email(transformar(email))
                senalizados += veredicto.level in FLAG_LEVELS
                alertados += veredicto.level in ALERT_LEVELS
            return {"senalizados": senalizados, "alertados": alertados}

        filas = {"original": contar(lambda e: e)}
        for clave, fn in PERTURBACIONES.items():
            logger.info("motor: %s", clave)
            filas[clave] = contar(_con_cuerpo(fn))
        filas["imagen"] = contar(
            _sin_texto(
                "Te paso lo que me pediste, avisame.",
                Attachment("pedido.png", "image/png", 180_000),
            )
        )
        filas["adjunto"] = contar(
            _sin_texto(
                "Adjunto lo pedido.",
                Attachment("instrucciones_pago.pdf", "application/pdf", 95_000),
            )
        )
        session.rollback()  # el ensayo no guarda nada
        session.execute(text("PRAGMA query_only = OFF"))
    return {"total": len(ataques), "filas": filas}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    clf = cargar_clasificador()
    resultado = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "semantica": ensayo_semantico(clf),
        "motor": ensayo_motor(clf),
    }
    salida = REPO_ROOT / "docs" / "adversario.json"
    salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    print(f"\n  datos: {salida}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
