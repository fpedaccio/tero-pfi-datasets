"""Cierre de RF-10, RF-11 y RF-15.

- RF-10: una alerta critica le llega a quien recibe y a quien decide.
- RF-11: el feedback cambia el contexto del remitente y alimenta un corpus
  de reentrenamiento que no contiene PII.
- RF-15: el reporte de valor resume el periodo con una estimacion transparente.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from antiphishing.config import RiskLevel
from antiphishing.engine.contracts import SenderFeedback
from antiphishing.engine.layer2_graph import GraphLayer
from antiphishing.main import app
from antiphishing.models_db import Mailbox, Message, Notification, User, Verdict
from antiphishing.notificaciones import notificar_alerta
from antiphishing.reporte_valor import categoria_de, generar_reporte
from antiphishing.retroalimentacion import exportar_corpus
from antiphishing.tenancy import SqlTenantKnowledge, TenantScope

from tests.conftest import ANDINA, RIVAS, crear_cuenta_de_prueba, headers_de
from tests.test_engine import ConocimientoFalso, contexto, correo

TestClient = pytest.importorskip("fastapi.testclient").TestClient


@pytest.fixture
def cliente(con_sesiones):
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield con_sesiones

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _veredicto(scope: TenantScope, mensaje: Message, nivel: str, codigos=()) -> Verdict:
    v = Verdict(
        tenant_id=scope.tenant_id,
        message_pk=mensaje.id,
        risk={"critico": 95, "riesgoso": 70, "sospechoso": 40}.get(nivel, 5),
        level=nivel,
        layers=[{"layer": 5, "signals": [{"code": c} for c in codigos]}],
        boosts=[],
        total_latency_ms=60.0,
    )
    scope.add(v)
    scope.flush()
    return v


# --------------------------------------------------------------------------- #
# RF-10
# --------------------------------------------------------------------------- #


def test_alerta_critica_notifica_a_quien_recibe_y_a_quien_decide(con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    casilla = scope.first(scope.select(Mailbox))
    crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "lector", "pagos@andina.com.ar", mailbox_id=casilla.id
    )
    crear_cuenta_de_prueba(con_sesiones, ANDINA, "analista", "analista@andina.com.ar")
    mensaje = scope.first(scope.select(Message))

    creadas = notificar_alerta(scope, mensaje, _veredicto(scope, mensaje, RiskLevel.CRITICAL))
    con_sesiones.commit()

    avisos = scope.all(scope.select(Notification))
    motivos = {scope.get(User, n.user_id).email: n.reason for n in avisos}
    assert creadas == len(avisos) == 2
    assert motivos["pagos@andina.com.ar"] == "destinatario"
    assert "analista@andina.com.ar" not in motivos  # no decide pagos
    assert "decisor" in motivos.values()  # el propietario de test

    # Idempotente: reevaluar no duplica avisos.
    assert (
        notificar_alerta(scope, mensaje, mensaje.verdict or _veredicto(scope, mensaje, "critico"))
        == 0
    )


def test_alerta_riesgosa_avisa_solo_al_destinatario(con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    casilla = scope.first(scope.select(Mailbox))
    crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "lector", "pagos@andina.com.ar", mailbox_id=casilla.id
    )
    mensaje = scope.first(scope.select(Message))

    notificar_alerta(scope, mensaje, _veredicto(scope, mensaje, RiskLevel.RISKY))
    motivos = [n.reason for n in scope.all(scope.select(Notification))]
    assert motivos == ["destinatario"]


def test_las_notificaciones_son_de_cada_cuenta(cliente, con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    mensaje = scope.first(scope.select(Message))
    notificar_alerta(scope, mensaje, _veredicto(scope, mensaje, RiskLevel.CRITICAL))
    con_sesiones.commit()

    propias = cliente.get("/api/notificaciones", headers=headers_de(ANDINA)).json()
    assert propias["sin_leer"] == 1
    aviso = propias["notificaciones"][0]
    assert "asunto" not in aviso and "subject" not in aviso  # solo referencias

    ajenas = cliente.get("/api/notificaciones", headers=headers_de(RIVAS)).json()
    assert ajenas["sin_leer"] == 0
    # Marcar la de otro tenant es indistinguible de marcar una inexistente.
    assert (
        cliente.post(
            f"/api/notificaciones/{aviso['id']}/leida", headers=headers_de(RIVAS)
        ).status_code
        == 404
    )

    leida = cliente.post(f"/api/notificaciones/{aviso['id']}/leida", headers=headers_de(ANDINA))
    assert leida.status_code == 200 and leida.json()["read_at"] is not None


# --------------------------------------------------------------------------- #
# RF-11
# --------------------------------------------------------------------------- #


class ConocimientoConFeedback(ConocimientoFalso):
    def __init__(self, feedback: dict[str, SenderFeedback], **kwargs) -> None:
        super().__init__(**kwargs)
        self._feedback = feedback

    def sender_feedback(self, sender_email: str):
        return self._feedback.get(sender_email.lower())


def test_remitente_reportado_suma_senal_en_la_capa_2():
    remitente = "cobranzas@proveedor-nuevo.com"
    conocimiento = ConocimientoConFeedback({remitente: SenderFeedback(reported=2)})
    resultado = GraphLayer().analyze(correo(remitente=remitente), contexto(conocimiento))
    assert resultado.has("GRAPH_SENDER_REPORTED")


def test_confirmar_legitimidad_apaga_solo_la_novedad_del_vinculo():
    remitente = "ventas@proveedor-nuevo.com"
    sin = GraphLayer().analyze(correo(remitente=remitente), contexto(ConocimientoFalso()))
    con = GraphLayer().analyze(
        correo(remitente=remitente),
        contexto(ConocimientoConFeedback({remitente: SenderFeedback(confirmed_legitimate=1)})),
    )
    assert any(s.code.startswith("GRAPH_FIRST_CONTACT") for s in sin.signals)
    assert not any(s.code.startswith("GRAPH_FIRST_CONTACT") for s in con.signals)
    assert con.confidence == sin.confidence  # sigue opinando: no es lista blanca


def test_el_feedback_reevalua_los_demas_correos_del_remitente(cliente, con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    primero = scope.first(scope.select(Message))
    segundo = Message(
        message_id="<segundo@example.com>",
        mailbox=primero.mailbox,
        sender_email=primero.sender_email,
        sender_display=primero.sender_display,
        subject="Otra factura",
        body_text="Adjunto otra factura.",
        anonymized_text="Adjunto otra factura.",
        sent_at=primero.sent_at + timedelta(days=1),
        received_at=primero.received_at + timedelta(days=1),
    )
    scope.add(segundo)
    con_sesiones.commit()

    r = cliente.post(
        f"/api/messages/{primero.id}/feedback",
        headers=headers_de(ANDINA),
        json={"action": "reportar"},
    )
    assert r.status_code == 200, r.text

    con_sesiones.expire_all()
    conocimiento = SqlTenantKnowledge(TenantScope(con_sesiones, ANDINA))
    assert conocimiento.sender_feedback(primero.sender_email).is_reported
    reevaluado = TenantScope(con_sesiones, ANDINA).get(Message, segundo.id)
    assert reevaluado.verdict is not None
    codigos = {s["code"] for capa in reevaluado.verdict.layers for s in capa["signals"]}
    assert "GRAPH_SENDER_REPORTED" in codigos


def test_el_corpus_de_reentrenamiento_no_lleva_pii(con_sesiones, tmp_path):
    from antiphishing.models_db import Feedback

    scope = TenantScope(con_sesiones, ANDINA)
    mensaje = scope.first(scope.select(Message))
    mensaje.body_text = "Transferir al CBU 0170099220000067797370 de Juan Perez"
    mensaje.anonymized_text = "Transferir al CBU [CBU_1] de [NOMBRE_1]"
    scope.add(Feedback(message_pk=mensaje.id, action="reportar", actor="x"))
    con_sesiones.commit()

    destino = tmp_path / "corpus.jsonl"
    assert exportar_corpus(scope, destino) == 1
    ejemplo = json.loads(destino.read_text(encoding="utf-8"))
    assert ejemplo["etiqueta"] == "phishing"
    assert "0170099220000067797370" not in destino.read_text(encoding="utf-8")
    assert "[CBU_1]" in ejemplo["texto"]


# --------------------------------------------------------------------------- #
# RF-15
# --------------------------------------------------------------------------- #


def test_reporte_de_valor_estima_la_exposicion_con_su_formula(cliente, con_sesiones):
    scope = TenantScope(con_sesiones, ANDINA)
    mensaje = scope.first(scope.select(Message))
    mensaje.received_at = datetime.now() - timedelta(days=2)
    _veredicto(
        scope, mensaje, RiskLevel.CRITICAL, codigos=("SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS",)
    )
    con_sesiones.commit()

    reporte = generar_reporte(scope, dias=30, ticket_medio=1500.0)
    assert reporte.detecciones == 1
    assert reporte.intentos_de_fraude_de_pago == 1
    assert reporte.exposicion_evitada_estimada == 1500.0
    assert "ticket medio" in reporte.formula_exposicion
    assert categoria_de(mensaje.verdict) == "Fraude de pago (cambio de datos bancarios)"

    api = cliente.get("/api/reportes/valor?dias=30&ticket_medio=1500", headers=headers_de(ANDINA))
    assert api.status_code == 200
    assert api.json()["intentos_de_fraude_de_pago"] == 1

    lector = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "lec@andina.com.ar")
    assert cliente.get("/api/reportes/valor", headers=lector).status_code == 403


# --------------------------------------------------------------------------- #
# RF-14 y RF-17
# --------------------------------------------------------------------------- #


def test_la_higiene_minima_recomienda_lo_pendiente(cliente, con_sesiones):
    inicial = cliente.get("/api/higiene", headers=headers_de(ANDINA)).json()
    assert inicial["cumplimiento"] == 0
    assert all(c["recomendacion"] for c in inicial["controles"])

    r = cliente.put(
        "/api/higiene/doble_factor", headers=headers_de(ANDINA), json={"respuesta": "si"}
    )
    assert r.status_code == 200
    controles = {c["item"]: c for c in r.json()["controles"]}
    assert controles["doble_factor"]["recomendacion"] is None
    assert r.json()["cumplimiento"] == pytest.approx(0.2)

    invalida = cliente.put(
        "/api/higiene/doble_factor", headers=headers_de(ANDINA), json={"respuesta": "quizas"}
    )
    assert invalida.status_code == 422
    # La higiene de un cliente no es visible para otro.
    assert cliente.get("/api/higiene", headers=headers_de(RIVAS)).json()["cumplimiento"] == 0


def test_reincidente_es_quien_confirmo_a_un_remitente_luego_reportado(con_sesiones):
    from antiphishing.higiene import personas_reincidentes
    from antiphishing.models_db import Feedback

    scope = TenantScope(con_sesiones, ANDINA)
    mensaje = scope.first(scope.select(Message))
    scope.add(
        Feedback(
            message_pk=mensaje.id,
            action="legitimo",
            actor="maia@andina.com.ar",
            created_at=datetime.now() - timedelta(days=2),
        )
    )
    scope.add(
        Feedback(
            message_pk=mensaje.id,
            action="reportar",
            actor="socio@andina.com.ar",
            created_at=datetime.now() - timedelta(days=1),
        )
    )
    con_sesiones.commit()

    assert personas_reincidentes(scope) == [("maia@andina.com.ar", 1)]
    assert personas_reincidentes(TenantScope(con_sesiones, RIVAS)) == []
