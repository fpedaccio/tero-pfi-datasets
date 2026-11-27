"""Tests de los niveles de visibilidad de contenido.

Documentan la respuesta del producto a una objecion real: "el empleado no
quiere que el jefe lea sus conversaciones". El administrador necesita el
veredicto, no la conversacion; el contenido solo aparece segun la politica del
tenant, la casilla propia se ve completa, y abrir un original ajeno deja
constancia auditada de quien y por que.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from antiphishing.main import app
from antiphishing.models_db import Mailbox, Message, Verdict
from antiphishing.tenancy import TenantScope

from tests.conftest import ANDINA, crear_cuenta_de_prueba, headers_de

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


def _con_veredicto(session, tenant_id: str, message: Message, level: str, risk: float) -> None:
    """Fija un veredicto persistido, sin correr el motor: el test es de visibilidad."""
    if message.verdict is None:
        message.verdict = Verdict(
            tenant_id=tenant_id, message_pk=message.id, risk=risk, level=level
        )
    else:
        message.verdict.risk = risk
        message.verdict.level = level
    session.commit()


def _mensaje_alerta(session, tenant_id: str = ANDINA) -> Message:
    """Un segundo correo del tenant, con CBU en el cuerpo y veredicto riesgoso."""
    scope = TenantScope(session, tenant_id)
    fila = Message(
        tenant_id=tenant_id,
        message_id=f"<alerta-{tenant_id}@test>",
        mailbox="pagos@andina.com.ar",
        sender_email="cobranzas@proveedor-nuevo.com",
        sender_display="Cobranzas",
        subject="Cambio de cuenta para transferencias",
        body_text="Transferir al CBU 0170099245000678901237 antes del viernes.",
        anonymized_text="Transferir al [CBU_1] antes del viernes.",
        received_at=datetime.now() - timedelta(hours=2),
        sent_at=datetime.now() - timedelta(hours=2),
    )
    scope.add(fila)
    session.flush()
    _con_veredicto(session, tenant_id, fila, "riesgoso", 74.0)
    return fila


def test_en_nivel_minimo_la_bandeja_no_muestra_asunto_ni_cuerpo(cliente, con_sesiones):
    """Con visibilidad minima, el panel conserva el veredicto y pierde el contenido."""
    alerta = _mensaje_alerta(con_sesiones)
    cliente.put("/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "minimo"})

    bandeja = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()
    fila = next(m for m in bandeja["messages"] if m["id"] == alerta.id)

    assert fila["contenido"] == "oculto"
    assert fila["subject"] == ""
    assert fila["preview"] == ""
    # Lo que protege sigue a la vista: remitente, nivel y riesgo.
    assert fila["sender_email"] == "cobranzas@proveedor-nuevo.com"
    assert fila["level"] == "riesgoso"
    assert fila["risk"] == 74.0

    detalle = cliente.get(f"/api/messages/{alerta.id}", headers=headers_de(ANDINA)).json()
    assert detalle["body_text"] == ""
    assert detalle["headers"] == {}


def test_en_nivel_intermedio_solo_las_alertas_muestran_texto_anonimizado(cliente, con_sesiones):
    """El default: las alertas se investigan anonimizadas, las conversaciones no se ven."""
    alerta = _mensaje_alerta(con_sesiones)

    scope = TenantScope(con_sesiones, ANDINA)
    legitimo = scope.first(scope.select(Message).where(Message.id != alerta.id))
    _con_veredicto(con_sesiones, ANDINA, legitimo, "limpio", 8.0)

    bandeja = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()
    filas = {m["id"]: m for m in bandeja["messages"]}

    assert filas[alerta.id]["contenido"] == "anonimizado"
    assert filas[alerta.id]["subject"] == "Cambio de cuenta para transferencias"
    assert "[CBU_1]" in filas[alerta.id]["preview"]
    assert "0170099" not in filas[alerta.id]["preview"]

    assert filas[legitimo.id]["contenido"] == "oculto"
    assert filas[legitimo.id]["subject"] == ""
    assert filas[legitimo.id]["preview"] == ""

    detalle = cliente.get(f"/api/messages/{alerta.id}", headers=headers_de(ANDINA)).json()
    assert "[CBU_1]" in detalle["body_text"]
    assert "0170099" not in detalle["body_text"]


def test_el_empleado_vinculado_a_su_casilla_ve_sus_correos_completos(cliente, con_sesiones):
    """La politica protege al empleado del panel, no de si mismo."""
    alerta = _mensaje_alerta(con_sesiones)
    cliente.put("/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "minimo"})

    scope = TenantScope(con_sesiones, ANDINA)
    casilla = scope.first(scope.select(Mailbox).where(Mailbox.email == "pagos@andina.com.ar"))
    duenio_de_casilla = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "lector", "pagos@andina.com.ar", mailbox_id=casilla.id
    )

    detalle = cliente.get(f"/api/messages/{alerta.id}", headers=duenio_de_casilla).json()
    assert detalle["contenido"] == "original"
    assert "0170099" in detalle["body_text"]


def test_abrir_el_original_queda_auditado_con_actor_y_motivo(cliente, con_sesiones):
    """Break-glass: se puede mirar, pero nunca en silencio."""
    alerta = _mensaje_alerta(con_sesiones)
    cliente.put("/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "minimo"})

    abierto = cliente.post(
        f"/api/messages/{alerta.id}/abrir-original",
        headers=headers_de(ANDINA),
        json={"motivo": "denuncia del empleado por transferencia sospechosa"},
    )
    assert abierto.status_code == 200, abierto.text
    assert abierto.json()["contenido"] == "original"
    assert "0170099" in abierto.json()["body_text"]

    registro = cliente.get("/api/audit", headers=headers_de(ANDINA)).json()
    apertura = next(r for r in registro if r["action"] == "mensaje:abrir-original")
    assert apertura["actor"] == "duenio@andina.com.ar"
    assert apertura["detail"]["motivo"] == "denuncia del empleado por transferencia sospechosa"
    # Referencias, jamas contenido: el asunto no viaja a la auditoria.
    assert "asunto" not in apertura["detail"]

    # Un lector no tiene break-glass.
    lector = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "lect@andina.com.ar")
    negado = cliente.post(
        f"/api/messages/{alerta.id}/abrir-original", headers=lector, json={"motivo": "x"}
    )
    assert negado.status_code == 403


def test_la_vista_de_privacidad_bajo_politica_restringida_se_audita(cliente, con_sesiones):
    """La pantalla de privacidad muestra el original: mismo trato que un break-glass."""
    alerta = _mensaje_alerta(con_sesiones)
    cliente.put("/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "minimo"})

    vista = cliente.get(f"/api/messages/{alerta.id}/privacy", headers=headers_de(ANDINA))
    assert vista.status_code == 200

    registro = cliente.get("/api/audit", headers=headers_de(ANDINA)).json()
    assert any(r["action"] == "privacidad:ver-original" for r in registro)

    lector = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "lector2@andina.com.ar")
    assert cliente.get(f"/api/messages/{alerta.id}/privacy", headers=lector).status_code == 403


def test_en_nivel_completo_todo_sigue_como_antes(cliente, con_sesiones):
    """El nivel completo es el comportamiento historico, para quien lo elija."""
    alerta = _mensaje_alerta(con_sesiones)
    cliente.put("/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "completo"})

    detalle = cliente.get(f"/api/messages/{alerta.id}", headers=headers_de(ANDINA)).json()
    assert detalle["contenido"] == "original"
    assert "0170099" in detalle["body_text"]


def test_el_texto_anonimizado_no_repite_el_asunto_en_el_cuerpo(cliente, con_sesiones):
    """El anonimizado se compone como asunto + cuerpo: hay que sacarle el asunto.

    ``anonymized_text`` es la anonimizacion de ``text_for_model``
    (``asunto + "\\n\\n" + cuerpo``). Servirlo tal cual como cuerpo hacia que la
    pantalla mostrara el asunto dos veces, porque ya lo muestra en su lugar.
    """
    alerta = _mensaje_alerta(con_sesiones)

    detalle = cliente.get(f"/api/messages/{alerta.id}", headers=headers_de(ANDINA)).json()
    assert detalle["contenido"] == "anonimizado"
    assert detalle["subject"] == "Cambio de cuenta para transferencias"
    # El cuerpo arranca por el cuerpo, no por el asunto repetido.
    assert detalle["body_text"].startswith("Transferir al [CBU_1]")
    assert "Cambio de cuenta" not in detalle["body_text"]

    fila = next(
        m
        for m in cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"]
        if m["id"] == alerta.id
    )
    assert fila["preview"].startswith("Transferir al [CBU_1]")
