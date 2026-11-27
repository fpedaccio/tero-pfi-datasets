"""Construccion de los perfiles conductuales y del grafo de relaciones.

Este modulo es el que convierte historial de correo en los "modelos
contextuales" que menciona la Seccion 3.4 del informe: el perfil estadistico
por remitente que consume la capa 1 y las aristas que consume la capa 2.

Lo comparten el generador del buzon sintetico y el conector Gmail: el backfill
inicial de una casilla real produce exactamente los mismos perfiles que el seed,
que es lo que permite que la demo y el uso real recorran el mismo codigo.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from antiphishing.ingest.base import Address, NormalizedEmail
from antiphishing.models_db import RelationshipRow, SenderProfileRow
from antiphishing.tenancy import TenantScope
from antiphishing.textutil import extract_signature, word_shingles

# Cantidad minima de correos para considerar a un remitente externo una
# contraparte frecuente del tenant (insumo de la capa 3).
COUNTERPART_MIN_MESSAGES = 3


@dataclass
class _ProfileAccumulator:
    sender_email: str
    message_count: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    hour_histogram: list[int] = field(default_factory=lambda: [0] * 24)
    mailers: dict[str, int] = field(default_factory=dict)
    signature_shingles: set[str] = field(default_factory=set)
    reply_to_domains: set[str] = field(default_factory=set)
    display_names: set[str] = field(default_factory=set)
    send_times: list[datetime] = field(default_factory=list)

    def observe(self, email: NormalizedEmail) -> None:
        self.message_count += 1
        stamp = email.sent_at

        if self.first_seen is None or stamp < self.first_seen:
            self.first_seen = stamp
        if self.last_seen is None or stamp > self.last_seen:
            self.last_seen = stamp

        self.hour_histogram[stamp.hour] += 1
        self.send_times.append(stamp)

        mailer = email.header("X-Mailer") or email.header("User-Agent")
        if mailer:
            self.mailers[mailer] = self.mailers.get(mailer, 0) + 1

        signature = extract_signature(email.body_text)
        if signature:
            self.signature_shingles.update(word_shingles(signature))

        if email.reply_to and email.reply_to.registrable_domain:
            self.reply_to_domains.add(email.reply_to.registrable_domain)

        if email.sender.display_name:
            self.display_names.add(email.sender.display_name)

    @property
    def mean_gap_hours(self) -> float:
        """Promedio de horas entre envios consecutivos de este remitente."""
        if len(self.send_times) < 2:
            return 0.0
        ordered = sorted(self.send_times)
        gaps = [
            (later - earlier).total_seconds() / 3600.0
            for earlier, later in zip(ordered, ordered[1:], strict=False)
        ]
        return sum(gaps) / len(gaps)


class ProfileBuilder:
    """Acumula observaciones de correos y las persiste como perfiles y aristas.

    Se acumula en memoria y se escribe una sola vez: construir el perfil de
    1.800 correos con un UPDATE por mensaje seria una consulta por correo,
    innecesaria cuando el backfill se procesa por lotes.
    """

    def __init__(self, scope: TenantScope) -> None:
        self._scope = scope
        self._profiles: dict[str, _ProfileAccumulator] = {}
        # (remitente, destinatario) -> [cantidad, primero, ultimo]
        self._edges: dict[tuple[str, str], list] = {}

    def observe(self, email: NormalizedEmail) -> None:
        """Registra un correo en los acumuladores."""
        sender = email.sender.email
        if not sender:
            return

        accumulator = self._profiles.get(sender)
        if accumulator is None:
            accumulator = _ProfileAccumulator(sender_email=sender)
            self._profiles[sender] = accumulator
        accumulator.observe(email)

        # El grafo se arma contra la casilla que recibio, no contra todos los
        # destinatarios del header: lo que interesa es el vinculo con el tenant.
        recipients = {email.mailbox.lower()} | {a.email for a in email.all_recipients if a.email}
        for recipient in recipients:
            if not recipient or recipient == sender:
                continue
            key = (sender, recipient)
            edge = self._edges.get(key)
            if edge is None:
                self._edges[key] = [1, email.sent_at, email.sent_at]
            else:
                edge[0] += 1
                edge[1] = min(edge[1], email.sent_at)
                edge[2] = max(edge[2], email.sent_at)

    def observe_all(self, emails: Iterable[NormalizedEmail]) -> None:
        for email in emails:
            self.observe(email)

    def flush(self, tenant_domains: Iterable[str] = ()) -> tuple[int, int]:
        """Escribe perfiles y aristas. Devuelve (perfiles, aristas) escritos.

        Hace upsert: si el perfil ya existe (por ejemplo, en una sincronizacion
        incremental de Gmail) se suman las observaciones nuevas en lugar de
        reemplazarlas.
        """
        own_domains = {d.lower() for d in tenant_domains}

        existing_profiles = {
            row.sender_email: row for row in self._scope.all(self._scope.select(SenderProfileRow))
        }
        for sender, acc in self._profiles.items():
            domain = Address(email=sender).registrable_domain
            is_counterpart = (
                domain not in own_domains and acc.message_count >= COUNTERPART_MIN_MESSAGES
            )
            row = existing_profiles.get(sender)
            if row is None:
                self._scope.add(
                    SenderProfileRow(
                        sender_email=sender,
                        message_count=acc.message_count,
                        first_seen=acc.first_seen or datetime.now(),
                        last_seen=acc.last_seen or datetime.now(),
                        hour_histogram=list(acc.hour_histogram),
                        mean_gap_hours=round(acc.mean_gap_hours, 3),
                        mailers=dict(acc.mailers),
                        signature_shingles=sorted(acc.signature_shingles),
                        reply_to_domains=sorted(acc.reply_to_domains),
                        display_names=sorted(acc.display_names),
                        is_counterpart=is_counterpart,
                    )
                )
            else:
                self._merge_profile(row, acc, is_counterpart)

        existing_edges = {
            (row.sender_email, row.recipient_email): row
            for row in self._scope.all(self._scope.select(RelationshipRow))
        }
        for (sender, recipient), (count, first, last) in self._edges.items():
            row = existing_edges.get((sender, recipient))
            if row is None:
                self._scope.add(
                    RelationshipRow(
                        sender_email=sender,
                        recipient_email=recipient,
                        message_count=count,
                        first_seen=first,
                        last_seen=last,
                    )
                )
            else:
                row.message_count += count
                row.first_seen = min(row.first_seen, first)
                row.last_seen = max(row.last_seen, last)

        self._scope.flush()
        written = (len(self._profiles), len(self._edges))
        self._profiles.clear()
        self._edges.clear()
        return written

    @staticmethod
    def _merge_profile(
        row: SenderProfileRow, acc: _ProfileAccumulator, is_counterpart: bool
    ) -> None:
        """Suma observaciones nuevas sobre un perfil ya persistido."""
        previous_count = row.message_count
        row.message_count = previous_count + acc.message_count

        if acc.first_seen is not None:
            row.first_seen = min(row.first_seen, acc.first_seen)
        if acc.last_seen is not None:
            row.last_seen = max(row.last_seen, acc.last_seen)

        histogram = list(row.hour_histogram or [0] * 24)
        histogram += [0] * max(0, 24 - len(histogram))
        for hour in range(24):
            histogram[hour] += acc.hour_histogram[hour]
        row.hour_histogram = histogram[:24]

        mailers = dict(row.mailers or {})
        for mailer, count in acc.mailers.items():
            mailers[mailer] = mailers.get(mailer, 0) + count
        row.mailers = mailers

        row.signature_shingles = sorted(set(row.signature_shingles or ()) | acc.signature_shingles)
        row.reply_to_domains = sorted(set(row.reply_to_domains or ()) | acc.reply_to_domains)
        row.display_names = sorted(set(row.display_names or ()) | acc.display_names)

        # Media ponderada de los intervalos, para no perder el historial previo.
        if row.message_count > 0:
            row.mean_gap_hours = round(
                (
                    (row.mean_gap_hours or 0.0) * previous_count
                    + acc.mean_gap_hours * acc.message_count
                )
                / row.message_count,
                3,
            )
        row.is_counterpart = row.is_counterpart or is_counterpart


def rebuild_profiles_from_messages(
    scope: TenantScope, tenant_domains: Iterable[str]
) -> tuple[int, int]:
    """Recalcula perfiles y grafo desde cero a partir de los correos guardados.

    Util despues de cambiar la logica de perfilado, y para la ablacion del
    experimento: garantiza que los modelos contextuales reflejen exactamente el
    historial persistido y no un acumulado de corridas anteriores.
    """
    from antiphishing.models_db import Message
    from antiphishing.persistence import message_row_to_normalized

    for row in scope.all(scope.select(SenderProfileRow)):
        scope.session.delete(row)
    for row in scope.all(scope.select(RelationshipRow)):
        scope.session.delete(row)
    scope.flush()

    builder = ProfileBuilder(scope)
    history = scope.all(
        scope.select(Message).where(Message.is_history.is_(True)).order_by(Message.sent_at)
    )
    for row in history:
        builder.observe(message_row_to_normalized(row))
    return builder.flush(tenant_domains)
