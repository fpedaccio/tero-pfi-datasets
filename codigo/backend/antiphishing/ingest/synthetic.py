"""Fuente de correo respaldada por el buzon sintetico ya sembrado.

Existe para que el protocolo ``EmailSource`` tenga mas de una implementacion real
y no sea una abstraccion decorativa: si el conector de Gmail fuera el unico, no
habria evidencia de que la interfaz sirve para intercambiar fuentes.

Su uso principal es la reingesta: volver a pasar el buzon sembrado por el
pipeline completo despues de cambiar la logica de una capa, para comparar
veredictos sin regenerar los datos.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

from antiphishing.ingest.base import NormalizedEmail
from antiphishing.models_db import Message
from antiphishing.persistence import message_row_to_normalized
from antiphishing.tenancy import TenantScope


class SyntheticSource:
    """Relee los correos ya persistidos de un tenant."""

    name = "synthetic"

    def __init__(self, scope: TenantScope, include_history: bool = False) -> None:
        self._scope = scope
        self._include_history = include_history

    def fetch(
        self,
        tenant_id: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> Iterator[NormalizedEmail]:
        """Devuelve correos del tenant, del mas antiguo al mas reciente."""
        del tenant_id  # la fuente ya esta ligada a su scope

        stmt = self._scope.select(Message).order_by(Message.received_at)
        if not self._include_history:
            stmt = stmt.where(Message.is_history.is_(False))
        if since is not None:
            stmt = stmt.where(Message.received_at >= since)
        if limit is not None:
            stmt = stmt.limit(limit)

        for row in self._scope.all(stmt):
            yield message_row_to_normalized(row)
