"""Tests de autenticacion: login, sesiones, invitaciones y modo demo.

Cada test documenta una garantia del sistema de acceso. Las garantias
importantes no son "el login funciona": son que el aislamiento entre clientes
tambien vale para las sesiones, que un 401 no filtra que direcciones tienen
cuenta, y que revocar de verdad revoca.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from antiphishing.main import app
from antiphishing.models_db import AuthSession, User
from antiphishing.tenancy import TenantScope

from tests.conftest import (
    ANDINA,
    CONTRASENA_DE_TEST,
    RIVAS,
    crear_cuenta_de_prueba,
    hash_de_contrasena_de_test,
    headers_de,
)

TestClient = pytest.importorskip("fastapi.testclient").TestClient


@pytest.fixture
def cliente(con_sesiones, monkeypatch):
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield con_sesiones

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


# --------------------------------------------------------------------------- #
# Sin sesion no hay datos
# --------------------------------------------------------------------------- #


def test_sin_sesion_todo_endpoint_del_tenant_devuelve_401(cliente):
    """El header X-Tenant-Id ya no abre nada: sin Bearer valido, 401."""
    for ruta in ("/api/inbox", "/api/dashboard", "/api/tenant", "/api/users"):
        respuesta = cliente.get(ruta)
        assert respuesta.status_code == 401, f"{ruta} respondio {respuesta.status_code}"

        con_header_viejo = cliente.get(ruta, headers={"X-Tenant-Id": ANDINA})
        assert con_header_viejo.status_code == 401, (
            f"{ruta} acepto el header X-Tenant-Id sin sesion"
        )


def test_el_token_de_un_tenant_no_abre_datos_de_otro(cliente):
    """La sesion determina el tenant: no hay forma de pedir datos ajenos."""
    bandeja = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()
    assert bandeja["tenant_id"] == ANDINA

    # Ni siquiera mandando el header viejo con otro tenant: se ignora.
    cruzado = cliente.get("/api/inbox", headers={**headers_de(ANDINA), "X-Tenant-Id": RIVAS}).json()
    assert cruzado["tenant_id"] == ANDINA


# --------------------------------------------------------------------------- #
# Login
# --------------------------------------------------------------------------- #


def test_login_valido_emite_token_y_actualiza_ultimo_acceso(cliente, con_sesiones):
    respuesta = cliente.post(
        "/api/auth/login",
        json={"email": "duenio@andina.com.ar", "password": CONTRASENA_DE_TEST},
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["token"].startswith("tero_")
    assert cuerpo["usuario"]["email"] == "duenio@andina.com.ar"
    assert cuerpo["tenant"]["id"] == ANDINA

    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(User).where(User.email == "duenio@andina.com.ar"))
    assert fila.last_access_at is not None

    # El token emitido abre la sesion.
    quien_soy = cliente.get(
        "/api/auth/session", headers={"Authorization": f"Bearer {cuerpo['token']}"}
    )
    assert quien_soy.status_code == 200
    assert quien_soy.json()["rol"] == "propietario"


def test_login_fallido_no_distingue_usuario_inexistente_de_contrasena_mala(cliente):
    """Un 401 que distingue los casos es un orakulo de que correos tienen cuenta."""
    inexistente = cliente.post(
        "/api/auth/login",
        json={"email": "nadie@andina.com.ar", "password": "cualquier-cosa"},
    )
    contrasena_mala = cliente.post(
        "/api/auth/login",
        json={"email": "duenio@andina.com.ar", "password": "incorrecta-seguro"},
    )
    assert inexistente.status_code == contrasena_mala.status_code == 401
    assert inexistente.json()["detail"] == contrasena_mala.json()["detail"]


def test_el_mismo_mail_en_dos_empresas_pide_elegir_empresa(cliente, con_sesiones):
    """El tecnico del MSP administra varias empresas con el mismo correo."""
    for tenant_id in (ANDINA, RIVAS):
        con_sesiones.add(
            User(
                tenant_id=tenant_id,
                email="tecnico@msp.com.ar",
                role="administrador",
                status="activo",
                password_hash=hash_de_contrasena_de_test(),
            )
        )
    con_sesiones.commit()

    ambiguo = cliente.post(
        "/api/auth/login",
        json={"email": "tecnico@msp.com.ar", "password": CONTRASENA_DE_TEST},
    ).json()
    assert ambiguo["requiere_empresa"] is True
    assert ambiguo["token"] is None
    assert {e["id"] for e in ambiguo["empresas"]} == {ANDINA, RIVAS}

    elegido = cliente.post(
        "/api/auth/login",
        json={
            "email": "tecnico@msp.com.ar",
            "password": CONTRASENA_DE_TEST,
            "tenant_id": RIVAS,
        },
    ).json()
    assert elegido["token"] is not None
    assert elegido["tenant"]["id"] == RIVAS


def test_el_hash_de_contrasena_jamas_sale_por_la_api(cliente):
    """Ni el login ni el listado de cuentas exponen material de credenciales."""
    login = cliente.post(
        "/api/auth/login",
        json={"email": "duenio@andina.com.ar", "password": CONTRASENA_DE_TEST},
    ).json()
    cuentas = cliente.get("/api/users", headers=headers_de(ANDINA)).json()

    import json

    for cuerpo in (login, cuentas):
        volcado = json.dumps(cuerpo)
        assert "password" not in volcado
        assert "argon2" not in volcado


# --------------------------------------------------------------------------- #
# Revocacion
# --------------------------------------------------------------------------- #


def test_logout_revoca_la_sesion_en_el_acto(cliente):
    headers = headers_de(ANDINA)
    assert cliente.get("/api/inbox", headers=headers).status_code == 200

    assert cliente.post("/api/auth/logout", headers=headers).status_code == 200

    despues = cliente.get("/api/inbox", headers=headers)
    assert despues.status_code == 401


def test_una_cuenta_suspendida_pierde_sus_sesiones_vivas(cliente, con_sesiones):
    """Suspender no es cosmetico: la pestana abierta del suspendido muere."""
    headers_analista = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "analista", "analista@andina.com.ar"
    )
    assert cliente.get("/api/inbox", headers=headers_analista).status_code == 200

    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(User).where(User.email == "analista@andina.com.ar"))
    suspension = cliente.put(
        f"/api/users/{fila.id}",
        headers=headers_de(ANDINA),
        json={"email": fila.email, "role": "analista", "status": "suspendido"},
    )
    assert suspension.status_code == 200, suspension.text

    assert cliente.get("/api/inbox", headers=headers_analista).status_code == 401


def test_una_sesion_vencida_no_abre_nada(cliente, con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    for sesion in scope.all(scope.select(AuthSession)):
        sesion.expires_at = datetime.now() - timedelta(minutes=1)
    con_sesiones.commit()

    assert cliente.get("/api/inbox", headers=headers_de(ANDINA)).status_code == 401


# --------------------------------------------------------------------------- #
# Invitaciones
# --------------------------------------------------------------------------- #


def _invitar(cliente, email: str = "nueva@andina.com.ar") -> tuple[int, str]:
    """Crea una cuenta sin acceso y genera su link. Devuelve (user_id, token)."""
    creada = cliente.post(
        "/api/users",
        headers=headers_de(ANDINA),
        json={"email": email, "role": "analista"},
    ).json()
    assert creada["has_access"] is False

    invitacion = cliente.post(
        f"/api/users/{creada['id']}/invitacion", headers=headers_de(ANDINA)
    ).json()
    token = invitacion["link"].rstrip("/").split("/")[-1]
    return creada["id"], token


def test_aceptar_la_invitacion_activa_la_cuenta_y_deja_sesion_iniciada(cliente):
    _, token = _invitar(cliente)

    vista = cliente.get(f"/api/invitaciones/{token}")
    assert vista.status_code == 200
    assert vista.json()["email"] == "nueva@andina.com.ar"
    assert vista.json()["empresa"] == "Distribuidora Andina SA"

    aceptada = cliente.post(
        f"/api/invitaciones/{token}/aceptar",
        json={"password": "mi-clave-nueva-larga", "full_name": "Nueva Persona"},
    )
    assert aceptada.status_code == 200, aceptada.text
    cuerpo = aceptada.json()
    assert cuerpo["usuario"]["status"] == "activo"
    assert cuerpo["usuario"]["has_access"] is True

    # Queda logueada, y su contrasena sirve para entrar de nuevo.
    sesion = cliente.get(
        "/api/auth/session", headers={"Authorization": f"Bearer {cuerpo['token']}"}
    )
    assert sesion.status_code == 200
    relogin = cliente.post(
        "/api/auth/login",
        json={"email": "nueva@andina.com.ar", "password": "mi-clave-nueva-larga"},
    )
    assert relogin.status_code == 200


def test_la_invitacion_se_acepta_una_sola_vez_y_vence(cliente, con_sesiones):
    user_id, token = _invitar(cliente)

    primera = cliente.post(
        f"/api/invitaciones/{token}/aceptar", json={"password": "clave-larga-uno"}
    )
    assert primera.status_code == 200

    # El mismo link no sirve dos veces: el hash se consumio al aceptar.
    repetida = cliente.post(
        f"/api/invitaciones/{token}/aceptar", json={"password": "clave-larga-dos"}
    )
    assert repetida.status_code == 404

    # Y una invitacion vencida es indistinguible de una inexistente.
    _, token_vencido = _invitar(cliente, email="tarde@andina.com.ar")
    scope = TenantScope(con_sesiones, ANDINA)
    fila = scope.first(scope.select(User).where(User.email == "tarde@andina.com.ar"))
    fila.invite_expires_at = datetime.now() - timedelta(hours=1)
    con_sesiones.commit()

    vencida = cliente.get(f"/api/invitaciones/{token_vencido}")
    inexistente = cliente.get("/api/invitaciones/tero_no-existe")
    assert vencida.status_code == inexistente.status_code == 404
    assert vencida.json()["detail"] == inexistente.json()["detail"]


# --------------------------------------------------------------------------- #
# Modo demo
# --------------------------------------------------------------------------- #


def test_en_modo_demo_el_conmutador_sigue_funcionando_sin_sesion(
    cliente, con_sesiones, monkeypatch
):
    """La exposicion de la tesis necesita cambiar de empresa en vivo, sin login."""
    from antiphishing.config import get_settings

    monkeypatch.setenv("AP_DEMO_MODE", "true")
    get_settings.cache_clear()
    try:
        lista = cliente.get("/api/tenants")
        assert lista.status_code == 200
        assert {t["id"] for t in lista.json()} == {ANDINA, RIVAS}

        bandeja = cliente.get("/api/inbox", headers={"X-Tenant-Id": RIVAS})
        assert bandeja.status_code == 200
        assert bandeja.json()["tenant_id"] == RIVAS

        sesion = cliente.get("/api/auth/session", headers={"X-Tenant-Id": ANDINA})
        assert sesion.status_code == 200
        assert sesion.json()["demo"] is True
    finally:
        get_settings.cache_clear()


def test_sin_modo_demo_la_lista_de_tenants_no_existe(cliente):
    """Con autenticacion activa nadie tiene por que ver la lista de clientes."""
    assert cliente.get("/api/tenants").status_code == 404
    assert cliente.get("/api/tenants", headers=headers_de(ANDINA)).status_code == 404
