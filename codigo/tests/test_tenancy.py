"""Tests del aislamiento logico multi-tenant.

Es la evidencia del requisito verificable que declara la Seccion 3.4 del
informe: ni los datos ni los modelos contextuales de un cliente resultan
accesibles para otro.
"""

from __future__ import annotations

import pytest
from antiphishing.models_db import (
    TENANT_SCOPED_TABLES,
    Mailbox,
    Message,
    SenderProfileRow,
)
from antiphishing.tenancy import TenantIsolationError, TenantScope

from tests.conftest import ANDINA, RIVAS


def _scopes(session) -> tuple[TenantScope, TenantScope]:
    return TenantScope(session, ANDINA), TenantScope(session, RIVAS)


def test_cada_tenant_ve_solo_sus_correos(two_tenants):
    andina, rivas = _scopes(two_tenants)

    andina_msgs = andina.all(andina.select(Message))
    rivas_msgs = rivas.all(rivas.select(Message))

    assert len(andina_msgs) == 1
    assert len(rivas_msgs) == 1
    assert andina_msgs[0].tenant_id == ANDINA
    assert rivas_msgs[0].tenant_id == RIVAS
    assert "Andina" in andina_msgs[0].subject
    assert "Rivas" in rivas_msgs[0].subject


def test_un_tenant_no_puede_leer_el_correo_de_otro_por_id(two_tenants):
    """El caso central: conocer el id de una fila ajena no alcanza para leerla."""
    andina, rivas = _scopes(two_tenants)

    ajeno = andina.all(andina.select(Message))[0]
    assert andina.get(Message, ajeno.id) is not None

    # Rivas conoce la clave primaria y aun asi no obtiene la fila.
    assert rivas.get(Message, ajeno.id) is None


def test_leer_fila_ajena_es_indistinguible_de_leer_una_inexistente(two_tenants):
    """No se filtra la existencia de datos ajenos por diferencia de respuesta."""
    _, rivas = _scopes(two_tenants)
    andina_scope, _ = _scopes(two_tenants)

    id_ajeno = andina_scope.all(andina_scope.select(Message))[0].id
    id_inexistente = 999_999

    assert rivas.get(Message, id_ajeno) == rivas.get(Message, id_inexistente) is None


def test_no_se_puede_escribir_una_fila_con_tenant_ajeno(two_tenants):
    andina, _ = _scopes(two_tenants)

    intruso = Message(
        tenant_id=RIVAS,  # tenant que no es el del scope
        message_id="<intruso@example.com>",
        mailbox="pagos@rivas-contadores.com.ar",
        sender_email="atacante@example.com",
        subject="Inyeccion",
        body_text="",
        sent_at=andina.all(andina.select(Message))[0].sent_at,
        received_at=andina.all(andina.select(Message))[0].received_at,
    )

    with pytest.raises(TenantIsolationError):
        andina.add(intruso)


def test_add_sin_tenant_lo_completa_con_el_del_scope(two_tenants):
    andina, _ = _scopes(two_tenants)

    casilla = Mailbox(email="compras@andina.com.ar", display_name="Compras")
    andina.add(casilla)
    two_tenants.flush()

    assert casilla.tenant_id == ANDINA


def test_assert_owned_rechaza_fila_ajena(two_tenants):
    andina, rivas = _scopes(two_tenants)
    fila_de_andina = andina.all(andina.select(Message))[0]

    andina.assert_owned(fila_de_andina)  # no levanta
    with pytest.raises(TenantIsolationError):
        rivas.assert_owned(fila_de_andina)


def test_count_esta_acotado_al_tenant(two_tenants):
    andina, rivas = _scopes(two_tenants)
    assert andina.count(Message) == 1
    assert rivas.count(Message) == 1


def test_el_conocimiento_del_motor_tambien_esta_aislado(two_tenants):
    """Los modelos contextuales, no solo los correos, respetan el aislamiento."""
    from datetime import datetime

    from antiphishing.tenancy import SqlTenantKnowledge

    andina, rivas = _scopes(two_tenants)

    andina.add(
        SenderProfileRow(
            sender_email="proveedor@ejemplo.com",
            message_count=42,
            first_seen=datetime(2026, 5, 1, 9, 0),
            last_seen=datetime(2026, 8, 1, 9, 0),
            hour_histogram=[0] * 9 + [42] + [0] * 14,
            is_counterpart=True,
        )
    )
    two_tenants.commit()

    conocimiento_andina = SqlTenantKnowledge(andina)
    conocimiento_rivas = SqlTenantKnowledge(rivas)

    assert conocimiento_andina.sender_profile("proveedor@ejemplo.com") is not None
    # El mismo remitente, para Rivas, es un desconocido.
    assert conocimiento_rivas.sender_profile("proveedor@ejemplo.com") is None

    assert conocimiento_andina.legitimate_domains() == frozenset({"andina.com.ar"})
    assert conocimiento_rivas.legitimate_domains() == frozenset({"rivas-contadores.com.ar"})


def test_toda_tabla_multi_tenant_declara_su_columna(two_tenants):
    """Red de seguridad: una tabla nueva sin tenant_id rompe este test.

    Evita que el aislamiento se degrade silenciosamente al agregar entidades.
    """
    for model in TENANT_SCOPED_TABLES:
        assert hasattr(model, "tenant_id"), f"{model.__name__} no declara tenant_id"

        columnas_indexadas = {
            tuple(col.name for col in index.columns) for index in model.__table__.indexes
        }
        constraints = {
            tuple(col.name for col in uc.columns)
            for uc in model.__table__.constraints
            if hasattr(uc, "columns")
        }
        cubierto = any(cols and cols[0] == "tenant_id" for cols in columnas_indexadas) or any(
            "tenant_id" in cols for cols in constraints
        )
        assert cubierto, f"{model.__name__} no indexa por tenant_id"


def test_scope_rechaza_modelo_sin_tenant(two_tenants):
    from antiphishing.models_db import Tenant

    andina, _ = _scopes(two_tenants)
    # La tabla de tenants no es multi-tenant: no debe consultarse por scope.
    with pytest.raises(TenantIsolationError):
        andina.select(Tenant)


def test_scope_exige_tenant_id(two_tenants):
    with pytest.raises(ValueError):
        TenantScope(two_tenants, "")
