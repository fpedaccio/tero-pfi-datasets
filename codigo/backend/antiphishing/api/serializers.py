"""Conversion de entidades a los esquemas de la API.

Aca vive tambien la **politica de visibilidad de contenido**: la decision de
que version del texto de un correo -original, anonimizada o ninguna- lleva cada
respuesta. Vive en el serializador y no en cada endpoint porque es la unica
manera de que ninguna ruta nueva pueda olvidarse de aplicarla: no existe un
camino que convierta un ``Message`` en respuesta sin pasar por aca.
"""

from __future__ import annotations

from dataclasses import dataclass

from antiphishing.api.schemas import (
    AttachmentOut,
    AuthOut,
    BoostOut,
    LayerOut,
    MessageDetail,
    MessageSummary,
    SignalOut,
    VerdictOut,
)
from antiphishing.config import RiskLevel
from antiphishing.engine.contracts import EngineVerdict
from antiphishing.models_db import Message, Verdict

PREVIEW_LENGTH = 160


@dataclass(frozen=True)
class PoliticaDeContenido:
    """Cuanto contenido de los correos ve la sesion actual.

    ``nivel`` es la politica del tenant (la fija el propietario):

    - ``completo``: todo original, el comportamiento historico del prototipo.
    - ``intermedio``: solo las **alertas** muestran asunto y texto anonimizado;
      un correo legitimo -una conversacion- no expone contenido. Es el default.
    - ``minimo``: nunca hay contenido; quedan los metadatos y el veredicto.

    ``casilla_propia`` es la excepcion que hace vivible la politica: sobre SU
    casilla vinculada, cada cuenta ve sus correos completos. Son sus propios
    mensajes; la politica protege a los empleados del panel, no de si mismos.
    """

    nivel: str = "completo"
    casilla_propia: str | None = None

    def fuente_para(self, row: Message) -> str:
        """'original' | 'anonimizado' | 'oculto' para este mensaje."""
        if self.casilla_propia and row.mailbox == self.casilla_propia:
            return "original"
        if self.nivel == "completo":
            return "original"
        verdict = row.verdict
        es_alerta = verdict is not None and verdict.level != RiskLevel.CLEAN
        if self.nivel == "intermedio" and es_alerta:
            return "anonimizado"
        return "oculto"


# Politica sin restricciones, para los caminos que ya pagaron su peaje: el
# break-glass auditado y las vistas del propio motor.
POLITICA_COMPLETA = PoliticaDeContenido(nivel="completo")


def _preview(body: str) -> str:
    flat = " ".join((body or "").split())
    return flat[:PREVIEW_LENGTH] + ("..." if len(flat) > PREVIEW_LENGTH else "")


def _cuerpo_anonimizado(row: Message) -> str:
    """Solo el cuerpo del texto anonimizado, sin el asunto que lo encabeza.

    ``anonymized_text`` es la anonimizacion de ``text_for_model``, que se compone
    como ``asunto + "\\n\\n" + cuerpo`` (ver ``NormalizedEmail.text_for_model``).
    Servirlo tal cual como cuerpo hacia que la pantalla mostrara el asunto dos
    veces: una en su lugar y otra al principio del texto.

    El corte es determinista y no heuristico: si la fila tiene asunto, entonces
    el separador existe y el primer bloque **es** el asunto anonimizado. Si no
    tiene, ``text_for_model`` ya venia sin ese prefijo y no hay nada que sacar.
    """
    texto = row.anonymized_text or ""
    if row.subject and "\n\n" in texto:
        return texto.split("\n\n", 1)[1]
    return texto


def verdict_row_to_out(row: Verdict | None) -> VerdictOut | None:
    if row is None:
        return None
    return VerdictOut(
        risk=row.risk,
        level=row.level,
        explanation=row.explanation or "",
        recommended_actions=list(row.recommended_actions or ()),
        triggered_layers=list(row.triggered_layers or ()),
        total_latency_ms=row.total_latency_ms or 0.0,
        semantic_backend=row.semantic_backend or "",
        layers=[
            LayerOut(
                layer=layer["layer"],
                name=layer["name"],
                score=layer["score"],
                confidence=layer["confidence"],
                latency_ms=layer.get("latency_ms", 0.0),
                note=layer.get("note", ""),
                signals=[SignalOut(**signal) for signal in layer.get("signals", ())],
            )
            for layer in (row.layers or ())
        ],
        boosts=[BoostOut(**boost) for boost in (row.boosts or ())],
    )


def verdict_to_out(verdict: EngineVerdict, semantic_backend: str = "") -> VerdictOut:
    payload = verdict.as_dict()
    return VerdictOut(
        risk=payload["risk"],
        level=payload["level"],
        explanation=payload["explanation"],
        recommended_actions=payload["recommended_actions"],
        triggered_layers=payload["triggered_layers"],
        total_latency_ms=payload["total_latency_ms"],
        semantic_backend=semantic_backend,
        layers=[
            LayerOut(
                layer=layer["layer"],
                name=layer["name"],
                score=layer["score"],
                confidence=layer["confidence"],
                latency_ms=layer["latency_ms"],
                note=layer["note"],
                signals=[SignalOut(**signal) for signal in layer["signals"]],
            )
            for layer in payload["layers"]
        ],
        boosts=[BoostOut(**boost) for boost in payload["boosts"]],
    )


def message_to_summary(row: Message, politica: PoliticaDeContenido) -> MessageSummary:
    verdict = row.verdict
    fuente = politica.fuente_para(row)
    if fuente == "original":
        subject = row.subject or "(sin asunto)"
        preview = _preview(row.body_text)
    elif fuente == "anonimizado":
        subject = row.subject or "(sin asunto)"
        preview = _preview(_cuerpo_anonimizado(row))
    else:
        subject = ""
        preview = ""

    return MessageSummary(
        id=row.id,
        message_id=row.message_id,
        mailbox=row.mailbox,
        sender_email=row.sender_email,
        sender_display=row.sender_display or "",
        subject=subject,
        preview=preview,
        contenido=fuente,
        received_at=row.received_at,
        source=row.source,
        has_attachments=bool(row.attachments),
        # Los metadatos y el veredicto se ven en cualquier nivel: son el punto
        # de la plataforma. Lo que la politica regula es el contenido.
        risk=verdict.risk if verdict else None,
        level=verdict.level if verdict else None,
        triggered_layers=list(verdict.triggered_layers or ()) if verdict else [],
        explanation=verdict.explanation if verdict else "",
        ground_truth=row.ground_truth,
        scenario=row.scenario,
    )


def message_to_detail(row: Message, politica: PoliticaDeContenido) -> MessageDetail:
    summary = message_to_summary(row, politica)
    fuente = summary.contenido
    if fuente == "original":
        body = row.body_text or ""
        headers = dict(row.headers or {})
    elif fuente == "anonimizado":
        body = _cuerpo_anonimizado(row)
        # Los encabezados crudos arrastran el asunto y otros rastros de
        # contenido: bajo politica restringida no viajan.
        headers = {}
    else:
        body = ""
        headers = {}

    return MessageDetail(
        **summary.model_dump(),
        body_text=body,
        reply_to=row.reply_to or "",
        recipients=[a.get("email", "") for a in (row.recipients or ())],
        cc=[a.get("email", "") for a in (row.cc or ())],
        thread_id=row.thread_id,
        headers=headers,
        attachments=[
            AttachmentOut(
                filename=a.get("filename", ""),
                content_type=a.get("content_type", ""),
                size_bytes=int(a.get("size_bytes") or 0),
            )
            for a in (row.attachments or ())
        ],
        auth=AuthOut(
            spf=row.spf,
            dkim=row.dkim,
            dmarc=row.dmarc,
            all_pass=(row.spf == "pass" and row.dkim == "pass" and row.dmarc == "pass"),
        ),
        pii_counts=dict(row.pii_counts or {}),
        expected_layers=list(row.expected_layers or ()),
        verdict=verdict_row_to_out(row.verdict),
    )
