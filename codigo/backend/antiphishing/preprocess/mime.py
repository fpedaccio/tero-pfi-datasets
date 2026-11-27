"""Normalizacion de correo MIME a ``NormalizedEmail``.

Cubre lo que la Seccion 4 del informe describe como "analisis de encabezados y
cuerpo (MIME) con normalizacion de codificaciones; eliminacion de HTML y
artefactos de transporte".

Lo usan el conector Gmail -que entrega el mensaje RFC 822 crudo- y la ingesta de
archivos `.eml`. El buzon sintetico no pasa por aca: construye
``NormalizedEmail`` directamente, porque no tiene un MIME que interpretar.

El objetivo es que el motor reciba texto legible por una persona. Un cuerpo HTML
con tablas de maquetado, entidades escapadas y citas encadenadas degrada tanto al
lexico como al transformer: los dos fueron entrenados sobre texto plano.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import html
import logging
import re
from datetime import datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime

from antiphishing.ingest.base import (
    Address,
    Attachment,
    AuthResults,
    NormalizedEmail,
)

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]{1,600}>")
_BLOCK_RE = re.compile(r"<(script|style|head)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_BREAK_RE = re.compile(r"<br\s*/?>|</p>|</div>|</tr>", re.IGNORECASE)
_WS_RE = re.compile(r"[ \t\xa0]+")
_BLANKS_RE = re.compile(r"\n{3,}")

# Encabezados que se conservan. No se guarda el resto para no persistir el
# recorrido completo del mensaje, que no aporta a la deteccion y si engorda la
# base con datos de terceros.
KEEP_HEADERS = (
    "X-Mailer",
    "User-Agent",
    "Reply-To",
    "Return-Path",
    "Authentication-Results",
    "Received-SPF",
    "DKIM-Signature",
    "List-Unsubscribe",
    "X-Originating-IP",
    "Content-Type",
    "X-Priority",
    "Importance",
)

_AUTH_VALUE_RE = re.compile(
    r"\b(spf|dkim|dmarc)\s*=\s*(pass|fail|softfail|neutral|none|temperror|permerror)",
    re.IGNORECASE,
)


def html_to_text(payload: str) -> str:
    """Convierte HTML en texto legible preservando los saltos de bloque."""
    if not payload:
        return ""
    without_blocks = _BLOCK_RE.sub(" ", payload)
    with_breaks = _BREAK_RE.sub("\n", without_blocks)
    without_tags = _TAG_RE.sub(" ", with_breaks)
    unescaped = html.unescape(without_tags)
    collapsed = _WS_RE.sub(" ", unescaped)
    return _BLANKS_RE.sub("\n\n", collapsed).strip()


def parse_auth_results(raw: str) -> AuthResults:
    """Interpreta el encabezado ``Authentication-Results``.

    El formato varia entre proveedores, asi que se buscan los pares
    ``mecanismo=resultado`` en cualquier orden en lugar de asumir una estructura.
    """
    found = {"spf": "none", "dkim": "none", "dmarc": "none"}
    for mechanism, result in _AUTH_VALUE_RE.findall(raw or ""):
        found[mechanism.lower()] = result.lower()
    return AuthResults(**found)


def _best_body(message: EmailMessage) -> str:
    """Extrae el cuerpo, prefiriendo texto plano sobre HTML."""
    try:
        plain = message.get_body(preferencelist=("plain",))
        if plain is not None:
            content = plain.get_content()
            if isinstance(content, str) and content.strip():
                return content.strip()
    except (KeyError, LookupError, AttributeError):
        pass

    try:
        rich = message.get_body(preferencelist=("html",))
        if rich is not None:
            content = rich.get_content()
            if isinstance(content, str):
                return html_to_text(content)
    except (KeyError, LookupError, AttributeError):
        pass

    # Ultimo recurso: la carga cruda, decodificada como se pueda.
    payload = message.get_payload(decode=True)
    if isinstance(payload, bytes):
        charset = message.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset, errors="replace")
        except LookupError:
            text = payload.decode("utf-8", errors="replace")
        return html_to_text(text) if "<" in text else text.strip()
    return str(message.get_payload() or "").strip()


def _attachments(message: EmailMessage) -> tuple[Attachment, ...]:
    found: list[Attachment] = []
    for part in message.iter_attachments():
        filename = part.get_filename() or ""
        payload = part.get_payload(decode=True) or b""
        found.append(
            Attachment(
                filename=filename,
                content_type=part.get_content_type(),
                size_bytes=len(payload),
                # Se guarda el hash y no el contenido: alcanza para reconocer un
                # adjunto repetido y no obliga a almacenar el archivo.
                sha256=hashlib.sha256(payload).hexdigest() if payload else "",
            )
        )
    return tuple(found)


def _addresses(raw: str | None) -> tuple[Address, ...]:
    if not raw:
        return ()
    parts = [chunk for chunk in re.split(r",(?![^<]*>)", raw) if chunk.strip()]
    parsed = [Address.parse(chunk) for chunk in parts]
    return tuple(a for a in parsed if a.email)


def _parse_date(raw: str | None, fallback: datetime) -> datetime:
    if not raw:
        return fallback
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return fallback
    if parsed is None:
        return fallback
    # Se guarda naive en hora local, segun la convencion documentada en db.py.
    return (
        parsed.replace(tzinfo=None)
        if parsed.tzinfo is None
        else parsed.astimezone().replace(tzinfo=None)
    )


def normalize_message(
    message: EmailMessage,
    tenant_id: str,
    mailbox: str,
    source: str = "eml",
    received_at: datetime | None = None,
    thread_id: str | None = None,
) -> NormalizedEmail:
    """Convierte un ``EmailMessage`` ya interpretado en un correo del dominio."""
    now = received_at or datetime.now()
    sent_at = _parse_date(message.get("Date"), now)

    headers = {
        name: str(message.get(name)) for name in KEEP_HEADERS if message.get(name) is not None
    }

    auth = parse_auth_results(
        f"{message.get('Authentication-Results', '')} {message.get('Received-SPF', '')}"
    )
    # Si no hay encabezado de resultados pero si firma DKIM, al menos consta que
    # el mensaje venia firmado; verificarla no es tarea de este modulo.
    if auth.dkim == "none" and message.get("DKIM-Signature"):
        auth = AuthResults(spf=auth.spf, dkim="neutral", dmarc=auth.dmarc)

    reply_to_raw = message.get("Reply-To")
    reply_to = Address.parse(reply_to_raw) if reply_to_raw else None

    message_id = str(message.get("Message-ID") or "").strip()
    if not message_id:
        # Sin Message-ID se sintetiza uno estable por contenido, para que la
        # ingesta siga siendo idempotente.
        digest = hashlib.sha256(
            f"{message.get('Subject')}|{message.get('From')}|{sent_at.isoformat()}".encode()
        ).hexdigest()[:20]
        message_id = f"<sin-id-{digest}@antiphishing.local>"

    return NormalizedEmail(
        message_id=message_id,
        tenant_id=tenant_id,
        mailbox=mailbox.lower(),
        sender=Address.parse(str(message.get("From") or "")),
        subject=str(message.get("Subject") or "").strip(),
        body_text=_best_body(message),
        sent_at=sent_at,
        received_at=now,
        source=source,
        recipients=_addresses(message.get("To")),
        cc=_addresses(message.get("Cc")),
        reply_to=reply_to,
        thread_id=thread_id,
        in_reply_to=str(message.get("In-Reply-To") or "") or None,
        headers=headers,
        attachments=_attachments(message),
        auth=auth,
    )


def normalize_raw_bytes(
    raw: bytes,
    tenant_id: str,
    mailbox: str,
    source: str = "eml",
    received_at: datetime | None = None,
    thread_id: str | None = None,
) -> NormalizedEmail:
    """Interpreta un mensaje RFC 822 crudo y lo normaliza.

    Es el punto de entrada del conector Gmail, que entrega exactamente esto.
    """
    message = email.message_from_bytes(raw, policy=email.policy.default)
    return normalize_message(
        message,  # type: ignore[arg-type]
        tenant_id=tenant_id,
        mailbox=mailbox,
        source=source,
        received_at=received_at,
        thread_id=thread_id,
    )


def normalize_eml_file(
    path,
    tenant_id: str,
    mailbox: str,
    received_at: datetime | None = None,
) -> NormalizedEmail:
    """Normaliza un archivo ``.eml`` del disco."""
    from pathlib import Path

    data = Path(path).read_bytes()
    return normalize_raw_bytes(
        data, tenant_id=tenant_id, mailbox=mailbox, source="eml", received_at=received_at
    )
