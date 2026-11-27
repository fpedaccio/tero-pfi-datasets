"""Tests del contrato que la extension de Chrome asume sobre POST /api/analyze.

La extension "Tero para Gmail" (extension/) manda cada correo abierto en Gmail
a este endpoint desde su service worker, con el token de sesion de las opciones
como ``Authorization: Bearer tero_...``. Estos casos fijan las tres garantias
que hacen viable ese cliente; si alguna se rompe, la extension falla en
silencio dentro de Gmail, que es el peor lugar para enterarse.

1. La casilla Gmail del usuario no necesita estar registrada como casilla del
   tenant: el analisis en vivo acepta cualquier ``mailbox``.
2. Los encabezados con los que viaja el fetch de una extension (el ``Origin:
   chrome-extension://...`` que el navegador agrega solo) son inertes: ni
   rechazan el pedido ni cambian la respuesta.
3. El analisis es efimero: el correo enviado jamas se persiste. Es la promesa
   del pie del banner ("este correo no se guardo en ningun lado") y del texto
   de privacidad del consentimiento.
"""

from __future__ import annotations

import pytest
from antiphishing.main import app
from antiphishing.models_db import Message, User
from sqlalchemy import func, select

from tests.conftest import ANDINA

TestClient = pytest.importorskip("fastapi.testclient").TestClient


@pytest.fixture
def cliente(two_tenants, monkeypatch):
    """Cliente HTTP contra la base temporal de los tests."""
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield two_tenants

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def token_de_extension(two_tenants) -> str:
    """Token de sesion valido para una cuenta de Andina.

    Es exactamente lo que la extension guarda en sus opciones y envia como
    ``Authorization: Bearer``: una sesion emitida por el backend, de la que se
    deriva el tenant. La extension jamas manda ``X-Tenant-Id``.
    """
    from antiphishing.api.routes_auth import crear_sesion
    from antiphishing.config import get_settings

    usuario = User(
        tenant_id=ANDINA,
        email="carla@andina.com.ar",
        full_name="Carla Bianchi",
        role="propietario",
        status="activo",
    )
    two_tenants.add(usuario)
    two_tenants.commit()
    token, _vence = crear_sesion(two_tenants, usuario, get_settings(), client="extension")
    two_tenants.commit()
    return token


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# El correo que la extension arma desde el DOM de Gmail: remitente con nombre y
# direccion, y la casilla Gmail personal del usuario como mailbox.
CORREO_DESDE_GMAIL = {
    "sender": "Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>",
    "subject": "Factura del mes de julio",
    "body": "Hola, te paso la factura de julio. Cualquier cosa avisame.",
    "mailbox": "usuario@gmail.com",
}


def _contar_mensajes(sesion) -> int:
    return sesion.execute(select(func.count()).select_from(Message)).scalar_one()


def test_analyze_acepta_casilla_no_registrada_del_tenant(cliente, token_de_extension):
    """La extension SIEMPRE manda la casilla Gmail del usuario como mailbox.

    Esa casilla casi nunca esta registrada en el tenant, y no puede hacer
    falta: el 400 "El tenant no tiene casillas cargadas" solo debe saltar
    cuando el mailbox viene vacio y el tenant no tiene ninguna casilla que usar
    de reemplazo.
    """
    respuesta = cliente.post(
        "/api/analyze", headers=_headers(token_de_extension), json=CORREO_DESDE_GMAIL
    )
    assert respuesta.status_code == 200, respuesta.text

    cuerpo = respuesta.json()
    assert cuerpo["verdict"]["level"] in {"limpio", "sospechoso", "riesgoso", "critico"}
    assert 0 <= cuerpo["verdict"]["risk"] <= 100
    # El detalle que el banner despliega tiene que venir completo.
    assert len(cuerpo["verdict"]["layers"]) == 5
    assert isinstance(cuerpo["pii_counts"], dict)


def test_analyze_ignora_encabezados_extra_de_la_extension(cliente, token_de_extension):
    """El fetch del service worker viaja con encabezados que un navegador comun
    no manda: el ``Origin: chrome-extension://...`` que Chrome agrega solo.

    Tienen que ser inertes. En particular, el middleware de CORS no debe
    rechazar el pedido aunque ese origen no figure entre los permitidos: el
    fetch del service worker esta exento de CORS por los host_permissions del
    manifest, y el servidor no tiene que interponerse.
    """
    respuesta = cliente.post(
        "/api/analyze",
        headers={
            **_headers(token_de_extension),
            "Origin": "chrome-extension://abcdefghijklmnop",
            "X-Tero-Extension": "0.1.0",
        },
        json=CORREO_DESDE_GMAIL,
    )
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["verdict"]["level"] in {
        "limpio",
        "sospechoso",
        "riesgoso",
        "critico",
    }


def test_analyze_no_persiste_el_correo(cliente, two_tenants, token_de_extension):
    """La promesa de analisis efimero: la tabla Message no crece tras el POST.

    Es la garantia que el banner le muestra al usuario en cada veredicto y la
    que el texto de consentimiento promete antes del primer analisis.
    """
    antes = _contar_mensajes(two_tenants)

    respuesta = cliente.post(
        "/api/analyze", headers=_headers(token_de_extension), json=CORREO_DESDE_GMAIL
    )
    assert respuesta.status_code == 200, respuesta.text

    assert _contar_mensajes(two_tenants) == antes


def test_el_lote_evalua_varias_filas_en_una_sola_peticion(cliente, token_de_extension):
    """La vista de lista son ~50 filas: pedirlas de a una no es viable.

    Cada respuesta trae lo justo para pintar una marca en la fila -riesgo, nivel y
    una consigna de una linea- y se marca `preliminar`, porque el analisis se hizo
    con el fragmento que muestra el buzon y no con el cuerpo completo.
    """
    respuesta = cliente.post(
        "/api/analyze/lote",
        headers=_headers(token_de_extension),
        json={
            "mensajes": [
                {
                    "id": "fila-1",
                    "sender": "Marisa Lopez <marisa.lopez@quimicadelsur.com.ar>",
                    "subject": "Factura de julio",
                    "body": "Te paso la factura del mes.",
                    "mailbox": "usuario@gmail.com",
                },
                {
                    "id": "fila-2",
                    "sender": "Banco <alertas@bancodeIplata.com.ar>",
                    "subject": "Verificacion urgente de CBU",
                    "body": "Validá tu CBU en las próximas 2 horas o se suspende la cuenta.",
                    "mailbox": "usuario@gmail.com",
                },
            ]
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    resultados = respuesta.json()["resultados"]

    # El orden y los identificadores se conservan: la extension correlaciona la
    # respuesta con la fila del DOM por ese id.
    assert [r["id"] for r in resultados] == ["fila-1", "fila-2"]
    for r in resultados:
        assert r["preliminar"] is True
        assert r["consigna"], "cada fila necesita una consigna para mostrar"
        assert 0.0 <= r["risk"] <= 100.0


def test_el_lote_no_persiste_nada(cliente, token_de_extension, two_tenants):
    """Analizar la lista completa no puede dejar rastro de esos correos."""
    from antiphishing.models_db import Message

    antes = two_tenants.query(Message).count()
    cliente.post(
        "/api/analyze/lote",
        headers=_headers(token_de_extension),
        json={"mensajes": [{"id": "x", "sender": "a@b.com", "subject": "hola", "body": "texto"}]},
    )
    assert two_tenants.query(Message).count() == antes


def test_el_lote_tiene_tope_de_tamano(cliente, token_de_extension):
    """Sin tope, una pestana podria pedir miles de inferencias en una peticion."""
    respuesta = cliente.post(
        "/api/analyze/lote",
        headers=_headers(token_de_extension),
        json={"mensajes": [{"id": str(i), "sender": "a@b.com", "subject": "x"} for i in range(80)]},
    )
    assert respuesta.status_code == 422


# --------------------------------------------------------------------------- #
# Correo que ya esta en la bandeja: veredicto guardado y respuesta real
# --------------------------------------------------------------------------- #

# El correo que two_tenants siembra en Andina, tal como la extension lo leeria
# en la pagina: con nombre visible, el asunto con otra caja y espacios de mas.
CORREO_INGERIDO = {
    "sender": "Proveedor Ejemplo <Proveedor@Ejemplo.com>",
    "subject": "  factura para Distribuidora Andina SA ",
    "body": "Adjunto la factura del mes.",
    "mailbox": "pagos@andina.com.ar",
    "buscar_en_bandeja": True,
}


def _guardar_veredicto(sesion, riesgo: float = 71.0) -> int:
    """Le pone al correo sembrado de Andina el veredicto que tendria en el panel."""
    from antiphishing.models_db import Verdict

    mensaje = sesion.execute(select(Message).where(Message.tenant_id == ANDINA)).scalar_one()
    sesion.add(
        Verdict(
            tenant_id=ANDINA,
            message_pk=mensaje.id,
            risk=riesgo,
            level="riesgoso",
            explanation="Veredicto de la bandeja.",
            recommended_actions=["Verificar por otro canal"],
            layers=[],
            boosts=[],
            triggered_layers=[2],
            total_latency_ms=10.0,
            engine_version="test",
            semantic_backend="beto",
        )
    )
    sesion.commit()
    return mensaje.id


def test_si_el_correo_esta_en_la_bandeja_devuelve_su_veredicto_y_su_id(
    cliente, two_tenants, token_de_extension
):
    """El veredicto guardado se calculo con el correo completo: gana sobre el efimero."""
    id_guardado = _guardar_veredicto(two_tenants)

    respuesta = cliente.post(
        "/api/analyze", headers=_headers(token_de_extension), json=CORREO_INGERIDO
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["origen"] == "bandeja"
    assert cuerpo["message_id"] == id_guardado
    assert cuerpo["verdict"]["risk"] == 71.0
    assert cuerpo["verdict"]["explanation"] == "Veredicto de la bandeja."


def test_sin_pedirlo_no_se_busca_en_la_bandeja(cliente, two_tenants, token_de_extension):
    """El panel ("Analizar") no lo pide: el texto pegado se analiza en el momento."""
    _guardar_veredicto(two_tenants)
    sin_buscar = {**CORREO_INGERIDO, "buscar_en_bandeja": False}

    cuerpo = cliente.post(
        "/api/analyze", headers=_headers(token_de_extension), json=sin_buscar
    ).json()
    assert cuerpo["origen"] == "efimero"
    assert cuerpo["message_id"] is None


def test_un_correo_que_no_esta_se_analiza_en_el_momento(cliente, token_de_extension):
    otro = {**CORREO_DESDE_GMAIL, "buscar_en_bandeja": True}

    cuerpo = cliente.post("/api/analyze", headers=_headers(token_de_extension), json=otro).json()
    assert cuerpo["origen"] == "efimero"
    assert cuerpo["message_id"] is None
    assert len(cuerpo["verdict"]["layers"]) == 5


def test_un_lector_no_encuentra_correos_de_otra_casilla(cliente, two_tenants):
    """Sin esta regla, un lector leeria el veredicto de un correo ajeno adivinando
    remitente y asunto. Es la misma que rige para responder."""
    from antiphishing.api.routes_auth import crear_sesion
    from antiphishing.config import get_settings

    _guardar_veredicto(two_tenants)
    lector = User(
        tenant_id=ANDINA,
        email="lector@andina.com.ar",
        full_name="Lector",
        role="lector",
        status="activo",
    )
    two_tenants.add(lector)
    two_tenants.commit()
    token, _vence = crear_sesion(two_tenants, lector, get_settings(), client="extension")
    two_tenants.commit()

    cuerpo = cliente.post("/api/analyze", headers=_headers(token), json=CORREO_INGERIDO).json()
    assert cuerpo["origen"] == "efimero"
    assert cuerpo["message_id"] is None


def test_desde_la_extension_se_reporta_con_el_endpoint_del_panel(
    cliente, two_tenants, token_de_extension
):
    """El id que devuelve el analisis es el que usa POST /messages/{id}/feedback."""
    from antiphishing.models_db import Feedback

    _guardar_veredicto(two_tenants)
    id_guardado = cliente.post(
        "/api/analyze", headers=_headers(token_de_extension), json=CORREO_INGERIDO
    ).json()["message_id"]

    respuesta = cliente.post(
        f"/api/messages/{id_guardado}/feedback",
        headers=_headers(token_de_extension),
        json={"action": "reportar"},
    )
    assert respuesta.status_code == 200, respuesta.text
    fila = two_tenants.execute(select(Feedback)).scalar_one()
    assert (fila.action, fila.actor) == ("reportar", "carla@andina.com.ar")
