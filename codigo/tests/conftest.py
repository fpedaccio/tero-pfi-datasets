"""Fixtures compartidas: base temporal y datos minimos de dos tenants."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

ANDINA = "tenant-andina"
RIVAS = "tenant-rivas"

# Contrasena de las cuentas de test. El hash se calcula una sola vez por corrida
# (argon2 es deliberadamente costoso) y se reutiliza en todas las cuentas.
CONTRASENA_DE_TEST = "clave-de-test-2026"
_hash_de_test: str | None = None


def hash_de_contrasena_de_test() -> str:
    global _hash_de_test
    if _hash_de_test is None:
        from antiphishing.seguridad import hashear_contrasena

        _hash_de_test = hashear_contrasena(CONTRASENA_DE_TEST)
    return _hash_de_test


def headers_de(tenant_id: str) -> dict[str, str]:
    """Encabezado de sesion del propietario de test del tenant."""
    return {"Authorization": f"Bearer tero_test_{tenant_id}"}


def crear_cuenta_de_prueba(
    session: Session,
    tenant_id: str,
    rol: str,
    email: str,
    mailbox_id: int | None = None,
) -> dict[str, str]:
    """Cuenta activa + sesion viva con el rol pedido. Devuelve sus headers.

    Inserta la sesion directo en la base en lugar de pasar por el login: los
    tests de roles no necesitan pagar un argon2 + un request por cada caso, y
    el login tiene sus propios tests dedicados.
    """
    from antiphishing.models_db import AuthSession, User
    from antiphishing.seguridad import hash_de_token

    usuario = User(
        tenant_id=tenant_id,
        email=email,
        full_name=email.split("@")[0],
        role=rol,
        status="activo",
        password_hash=hash_de_contrasena_de_test(),
        mailbox_id=mailbox_id,
    )
    session.add(usuario)
    session.flush()

    token = f"tero_test_{tenant_id}_{usuario.id}"
    session.add(
        AuthSession(
            tenant_id=tenant_id,
            user_id=usuario.id,
            token_hash=hash_de_token(token),
            client="web",
            expires_at=datetime.now() + timedelta(days=30),
        )
    )
    session.commit()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def db_session(tmp_path, monkeypatch) -> Iterator[Session]:
    """Sesion contra una base SQLite temporal, con el esquema ya creado."""
    monkeypatch.setenv("AP_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("AP_MASTER_KEY", "clave-de-test-no-usar-en-produccion")

    from antiphishing import db as db_module
    from antiphishing.config import get_settings

    get_settings.cache_clear()
    db_module.reset_engine()
    db_module.create_all()

    session = db_module.get_session_factory()()
    try:
        yield session
    finally:
        session.close()
        db_module.reset_engine()
        get_settings.cache_clear()


@pytest.fixture
def two_tenants(db_session: Session) -> Session:
    """Dos tenants con una casilla y un correo cada uno."""
    from antiphishing.models_db import Mailbox, Message, Tenant

    base = datetime(2026, 8, 10, 9, 30)

    for tenant_id, name, domain in (
        (ANDINA, "Distribuidora Andina SA", "andina.com.ar"),
        (RIVAS, "Estudio Contable Rivas", "rivas-contadores.com.ar"),
    ):
        db_session.add(Tenant(id=tenant_id, name=name, domains=[domain]))
        db_session.add(
            Mailbox(
                tenant_id=tenant_id,
                email=f"pagos@{domain}",
                display_name="Pagos",
                role="administracion",
            )
        )
        db_session.add(
            Message(
                tenant_id=tenant_id,
                message_id=f"<msg-{tenant_id}@example.com>",
                mailbox=f"pagos@{domain}",
                sender_email="proveedor@ejemplo.com",
                sender_display="Proveedor Ejemplo",
                subject=f"Factura para {name}",
                body_text="Adjunto la factura del mes.",
                sent_at=base,
                received_at=base + timedelta(minutes=1),
            )
        )

    db_session.commit()
    return db_session


@pytest.fixture
def con_sesiones(two_tenants: Session) -> Session:
    """Suma a cada tenant un propietario activo con sesion iniciada.

    El token de cada propietario es ``tero_test_<tenant>`` (ver ``headers_de``):
    los tests de la API autentican con el, sin pagar un login por test. Los
    tests que solo tocan la base usan ``two_tenants`` y no pagan este costo.
    """
    from antiphishing.models_db import AuthSession, User
    from antiphishing.seguridad import hash_de_token

    for tenant_id, domain in (
        (ANDINA, "andina.com.ar"),
        (RIVAS, "rivas-contadores.com.ar"),
    ):
        duenio = User(
            tenant_id=tenant_id,
            email=f"duenio@{domain}",
            full_name="Duenio de Test",
            role="propietario",
            status="activo",
            password_hash=hash_de_contrasena_de_test(),
        )
        two_tenants.add(duenio)
        two_tenants.flush()
        two_tenants.add(
            AuthSession(
                tenant_id=tenant_id,
                user_id=duenio.id,
                token_hash=hash_de_token(f"tero_test_{tenant_id}"),
                client="web",
                expires_at=datetime.now() + timedelta(days=30),
            )
        )

    two_tenants.commit()
    return two_tenants
