"""Purga de correos por politica de conservacion.

Es la implementacion de lo que ``TenantProfile.retention_days`` promete desde el
alta: "pasado ese plazo los correos dejan de ser necesarios para la deteccion".
Hasta esta entrega el plazo se declaraba, se guardaba y se mostraba, pero nada
lo aplicaba: una pantalla de politica de conservacion sin purga detras.

Que se borra y que se conserva:

- Se borran los ``Message`` con ``received_at`` anterior al plazo, incluido el
  historial (``is_history=True``). ``Verdict`` y ``Feedback`` caen en cascada
  (claves foraneas con ``ondelete=CASCADE``; ``db.py`` activa
  ``PRAGMA foreign_keys=ON`` en cada conexion).
- Los agregados (``SenderProfileRow``, ``RelationshipRow``) se conservan: son
  estadistica derivada -conteos, histogramas de horario, formas de firma-, no
  contenido. Borrarlos degradaria las capas 1 y 2 sin devolverle privacidad a
  nadie: el texto del correo ya no existe.

Se corre en dos momentos: al arrancar la API (lifespan de ``main.py``) y a
demanda por CLI (``python -m antiphishing.cli purgar``), que es el gancho para
un cron externo. Un scheduler interno seria un modo de fallo silencioso mas en
un prototipo que se reinicia seguido.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from antiphishing.models_db import AuditLog, Message, Tenant, TenantProfile
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)


def purgar_correos_vencidos(
    scope: TenantScope,
    ahora: datetime | None = None,
    dry_run: bool = False,
) -> int:
    """Borra los correos del tenant mas viejos que su plazo de conservacion.

    Devuelve la cantidad de correos alcanzados. Con ``dry_run`` solo cuenta.
    Cada purga con efecto queda asentada en la auditoria del tenant.
    """
    perfil = scope.first(scope.select(TenantProfile))
    dias = perfil.retention_days if perfil is not None else 180
    limite = (ahora or datetime.now()) - timedelta(days=dias)

    vencidos = scope.all(scope.select(Message).where(Message.received_at < limite))
    if not vencidos or dry_run:
        return len(vencidos)

    for fila in vencidos:
        scope.session.delete(fila)

    scope.add(
        AuditLog(
            actor="sistema",
            action="retencion:purga",
            target=scope.tenant_id,
            detail={"borrados": len(vencidos), "dias": dias},
        )
    )
    scope.session.commit()
    return len(vencidos)


def purgar_todos_los_tenants(
    session,
    ahora: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Aplica la politica de cada tenant sobre toda la base."""
    resultado: dict[str, int] = {}
    for tenant in session.execute(select(Tenant).order_by(Tenant.id)).scalars().all():
        scope = TenantScope(session, tenant.id)
        borrados = purgar_correos_vencidos(scope, ahora=ahora, dry_run=dry_run)
        if borrados:
            resultado[tenant.id] = borrados
            logger.info(
                "retencion: %s correos %s en %s",
                borrados,
                "por borrar" if dry_run else "borrados",
                tenant.id,
            )
    return resultado
