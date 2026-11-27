"""Circuito de retroalimentacion del usuario (RF-11).

Cierra el lazo que la entrega anterior dejaba abierto: el feedback se guardaba
y se auditaba pero no tenia efecto. Ahora tiene dos, uno inmediato y uno
diferido:

1. **Efecto sobre el contexto (inmediato).** Reportar o confirmar un correo
   cambia lo que el tenant sabe de ese remitente (``SqlTenantKnowledge.
   sender_feedback``), y la capa 2 lo consume: un remitente reportado suma la
   senal ``GRAPH_SENDER_REPORTED``; uno confirmado como legitimo deja de
   puntuar por novedad del vinculo. Para que el efecto se vea sin esperar al
   proximo correo, se reevaluan los demas correos del mismo remitente.

2. **Corpus de reentrenamiento (diferido).** Cada correo reportado o confirmado
   es un ejemplo etiquetado por alguien del segmento, en espanol rioplatense,
   que es exactamente el dato que el corpus publico no tiene. Se exporta
   **solo el texto anonimizado**: el corpus nunca contiene PII (RNF-04).

``ignorar`` no tiene efecto: no afirma nada sobre el remitente.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from antiphishing.models_db import Feedback, Message
from antiphishing.tenancy import TenantScope

ETIQUETA_POR_ACCION = {"reportar": "phishing", "legitimo": "legitimo"}


def reevaluar_remitente(
    scope: TenantScope, sender_email: str, excluir_pk: int | None = None
) -> int:
    """Vuelve a puntuar los correos visibles de un remitente. Devuelve cuantos.

    El correo sobre el que se dio el feedback se excluye: su veredicto es lo que
    la persona juzgo, y reevaluarlo contra su propio reporte seria circular.
    """
    from antiphishing.pipeline import AnalysisPipeline

    filas = [
        fila
        for fila in scope.all(
            scope.select(Message).where(
                Message.sender_email == sender_email.lower(),
                Message.is_history.is_(False),
            )
        )
        if fila.id != excluir_pk
    ]
    if not filas:
        return 0
    pipeline = AnalysisPipeline(scope)
    for fila in filas:
        pipeline.score_row(fila, overwrite=True)
    return len(filas)


def ejemplos_etiquetados(scope: TenantScope) -> Iterator[dict[str, object]]:
    """Un ejemplo por correo con feedback concluyente; gana la ultima accion."""
    ultimas: dict[int, Feedback] = {}
    for fb in scope.all(scope.select(Feedback).order_by(Feedback.created_at)):
        if fb.action in ETIQUETA_POR_ACCION:
            ultimas[fb.message_pk] = fb

    for message_pk, fb in sorted(ultimas.items()):
        fila = scope.get(Message, message_pk)
        if fila is None or not fila.anonymized_text:
            continue
        veredicto = fila.verdict
        yield {
            "texto": fila.anonymized_text,
            "etiqueta": ETIQUETA_POR_ACCION[fb.action],
            "origen": "feedback",
            "fecha": fb.created_at.date().isoformat(),
            "nivel_del_motor": veredicto.level if veredicto is not None else None,
            "riesgo_del_motor": veredicto.risk if veredicto is not None else None,
        }


def exportar_corpus(scope: TenantScope, destino: Path) -> int:
    """Escribe el corpus de reentrenamiento en JSONL. Devuelve cuantos ejemplos."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with destino.open("w", encoding="utf-8") as salida:
        for ejemplo in ejemplos_etiquetados(scope):
            salida.write(json.dumps(ejemplo, ensure_ascii=False) + "\n")
            n += 1
    return n
