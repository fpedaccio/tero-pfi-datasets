"""Tests de la politica de conservacion.

Hasta esta entrega ``retention_days`` se declaraba en el alta citando la Ley
25.326 y nada lo aplicaba. Estos tests documentan que ahora la purga existe,
respeta el plazo de cada tenant y no se pasa al del vecino.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from antiphishing.models_db import AuditLog, Message, TenantProfile
from antiphishing.retencion import purgar_correos_vencidos, purgar_todos_los_tenants
from antiphishing.tenancy import TenantScope

from tests.conftest import ANDINA, RIVAS

AHORA = datetime(2026, 8, 20, 10, 0)


def _correo(session, tenant_id: str, sufijo: str, dias_atras: int) -> Message:
    scope = TenantScope(session, tenant_id)
    fila = Message(
        tenant_id=tenant_id,
        message_id=f"<{sufijo}-{tenant_id}@test>",
        mailbox=f"pagos@{'andina.com.ar' if tenant_id == ANDINA else 'rivas-contadores.com.ar'}",
        sender_email="proveedor@ejemplo.com",
        subject=f"Correo {sufijo}",
        body_text="Cuerpo de prueba.",
        sent_at=AHORA - timedelta(days=dias_atras),
        received_at=AHORA - timedelta(days=dias_atras),
    )
    scope.add(fila)
    session.commit()
    return fila


def _plazo(session, tenant_id: str, dias: int) -> None:
    scope = TenantScope(session, tenant_id)
    perfil = scope.first(scope.select(TenantProfile))
    if perfil is None:
        perfil = TenantProfile(tenant_id=tenant_id)
        scope.add(perfil)
    perfil.retention_days = dias
    session.commit()


def test_la_purga_borra_solo_lo_vencido_y_respeta_el_plazo_de_cada_tenant(two_tenants):
    """Cada empresa elige su plazo, y la purga aplica el de cada una."""
    _plazo(two_tenants, ANDINA, 30)
    _plazo(two_tenants, RIVAS, 365)

    viejo_andina = _correo(two_tenants, ANDINA, "viejo", dias_atras=90)
    nuevo_andina = _correo(two_tenants, ANDINA, "nuevo", dias_atras=5)
    viejo_rivas = _correo(two_tenants, RIVAS, "viejo", dias_atras=90)

    resultado = purgar_todos_los_tenants(two_tenants, ahora=AHORA)

    andina = TenantScope(two_tenants, ANDINA)
    ids_andina = {fila.id for fila in andina.all(andina.select(Message))}
    assert viejo_andina.id not in ids_andina, "el correo vencido sobrevivio a la purga"
    assert nuevo_andina.id in ids_andina, "la purga se llevo un correo dentro del plazo"

    # Rivas conserva 365 dias: su correo de 90 dias no esta vencido.
    rivas = TenantScope(two_tenants, RIVAS)
    assert viejo_rivas.id in {fila.id for fila in rivas.all(rivas.select(Message))}
    assert RIVAS not in resultado


def test_la_purga_no_toca_al_tenant_vecino(two_tenants):
    """Purgar una empresa no puede alcanzar los datos de otra."""
    _plazo(two_tenants, ANDINA, 30)
    _correo(two_tenants, ANDINA, "viejo", dias_atras=90)
    _correo(two_tenants, RIVAS, "viejo", dias_atras=90)

    scope = TenantScope(two_tenants, ANDINA)
    purgar_correos_vencidos(scope, ahora=AHORA)

    rivas = TenantScope(two_tenants, RIVAS)
    assert len(rivas.all(rivas.select(Message))) == 2  # el de la fixture + el viejo


def test_la_purga_queda_asentada_en_la_auditoria(two_tenants):
    _plazo(two_tenants, ANDINA, 30)
    _correo(two_tenants, ANDINA, "viejo", dias_atras=90)

    scope = TenantScope(two_tenants, ANDINA)
    borrados = purgar_correos_vencidos(scope, ahora=AHORA)
    assert borrados >= 1

    registro = scope.first(scope.select(AuditLog).where(AuditLog.action == "retencion:purga"))
    assert registro is not None
    assert registro.actor == "sistema"
    assert registro.detail["borrados"] == borrados
    assert registro.detail["dias"] == 30


def test_el_simulacro_cuenta_sin_borrar(two_tenants):
    """--dry-run responde cuanto borraria: sirve para decidir el plazo sin riesgo."""
    _plazo(two_tenants, ANDINA, 30)
    _correo(two_tenants, ANDINA, "viejo", dias_atras=90)

    scope = TenantScope(two_tenants, ANDINA)
    antes = len(scope.all(scope.select(Message)))
    contados = purgar_correos_vencidos(scope, ahora=AHORA, dry_run=True)

    assert contados >= 1
    assert len(scope.all(scope.select(Message))) == antes
    assert scope.first(scope.select(AuditLog).where(AuditLog.action == "retencion:purga")) is None
