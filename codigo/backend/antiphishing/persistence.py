"""Traduccion entre el correo normalizado del dominio y las filas de la base.

Concentrar la conversion en un solo lugar evita que el generador sintetico, el
conector Gmail y la evaluacion cada uno arme la fila a su manera y terminen
guardando campos distintos.

Aca tambien se aplica la anonimizacion antes de persistir: al guardar un correo
quedan en la fila el cuerpo original (que nunca sale del tenant), el texto
anonimizado (el unico que puede viajar a una inferencia remota) y el mapa de
reconstruccion cifrado con la clave derivada del tenant.
"""

from __future__ import annotations

from datetime import datetime

from antiphishing.config import get_settings
from antiphishing.ingest.base import (
    Address,
    Attachment,
    AuthResults,
    NormalizedEmail,
)
from antiphishing.models_db import Message
from antiphishing.preprocess.pii import PIIAnonymizer, TenantVault
from antiphishing.tenancy import TenantScope


def _address_to_json(address: Address) -> dict[str, str]:
    return {"email": address.email, "display_name": address.display_name}


def _address_from_json(payload: dict) -> Address:
    return Address(
        email=(payload.get("email") or "").lower(),
        display_name=payload.get("display_name") or "",
    )


def normalized_to_message_row(
    email: NormalizedEmail,
    anonymizer: PIIAnonymizer,
    vault: TenantVault,
) -> Message:
    """Convierte un correo del dominio en fila lista para persistir."""
    anonymization = anonymizer.anonymize(email.text_for_model)

    return Message(
        tenant_id=email.tenant_id,
        message_id=email.message_id,
        source=email.source,
        mailbox=email.mailbox.lower(),
        sender_email=email.sender.email,
        sender_display=email.sender.display_name,
        reply_to=email.reply_to.email if email.reply_to else "",
        recipients=[_address_to_json(a) for a in email.recipients],
        cc=[_address_to_json(a) for a in email.cc],
        subject=email.subject,
        body_text=email.body_text,
        anonymized_text=anonymization.text,
        pii_map=vault.seal(anonymization.mapping) if anonymization.has_pii else None,
        pii_counts=dict(anonymization.counts),
        sent_at=email.sent_at,
        received_at=email.received_at,
        thread_id=email.thread_id,
        in_reply_to=email.in_reply_to,
        headers=dict(email.headers),
        attachments=[
            {
                "filename": a.filename,
                "content_type": a.content_type,
                "size_bytes": a.size_bytes,
                "sha256": a.sha256,
            }
            for a in email.attachments
        ],
        spf=email.auth.spf,
        dkim=email.auth.dkim,
        dmarc=email.auth.dmarc,
        ground_truth=email.ground_truth,
        scenario=email.scenario,
        expected_layers=list(email.expected_layers),
    )


def message_row_to_normalized(row: Message) -> NormalizedEmail:
    """Reconstruye el correo del dominio desde su fila."""
    return NormalizedEmail(
        message_id=row.message_id,
        tenant_id=row.tenant_id,
        mailbox=row.mailbox,
        sender=Address(email=row.sender_email, display_name=row.sender_display or ""),
        subject=row.subject or "",
        body_text=row.body_text or "",
        sent_at=row.sent_at,
        received_at=row.received_at,
        source=row.source,
        recipients=tuple(_address_from_json(p) for p in (row.recipients or [])),
        cc=tuple(_address_from_json(p) for p in (row.cc or [])),
        reply_to=Address(email=row.reply_to) if row.reply_to else None,
        thread_id=row.thread_id,
        in_reply_to=row.in_reply_to,
        headers=dict(row.headers or {}),
        attachments=tuple(
            Attachment(
                filename=a.get("filename", ""),
                content_type=a.get("content_type", "application/octet-stream"),
                size_bytes=int(a.get("size_bytes") or 0),
                sha256=a.get("sha256", ""),
            )
            for a in (row.attachments or [])
        ),
        auth=AuthResults(spf=row.spf, dkim=row.dkim, dmarc=row.dmarc),
        ground_truth=row.ground_truth,
        scenario=row.scenario,
        expected_layers=tuple(row.expected_layers or ()),
    )


def restore_pii(row: Message, vault: TenantVault, text: str | None = None) -> str:
    """Devuelve el texto con la PII repuesta.

    Solo se usa para armar lo que ve el usuario dentro de su propio tenant. La
    boveda falla si el mapa no le pertenece.
    """
    mapping = vault.unseal(row.pii_map)
    target = text if text is not None else (row.anonymized_text or "")
    for marker in sorted(mapping, key=len, reverse=True):
        target = target.replace(marker, mapping[marker])
    return target


def store_email(
    scope: TenantScope,
    email: NormalizedEmail,
    anonymizer: PIIAnonymizer,
    vault: TenantVault | None = None,
    *,
    is_history: bool = False,
) -> Message:
    """Persiste un correo aplicando la anonimizacion. Idempotente por message_id."""
    existing = scope.first(scope.select(Message).where(Message.message_id == email.message_id))
    if existing is not None:
        return existing

    if vault is None:
        vault = TenantVault(scope.tenant_id, get_settings().master_key)

    row = normalized_to_message_row(email, anonymizer, vault)
    row.is_history = is_history
    scope.add(row)
    return row


def make_vault(tenant_id: str) -> TenantVault:
    return TenantVault(tenant_id, get_settings().master_key)


def utcnow() -> datetime:
    """Hora actual, naive, segun la convencion documentada en db.py."""
    return datetime.now()
