"""RF-06: la verificacion SPF/DKIM/DMARC como senal de la capa 3.

Los tests fijan las dos mitades del argumento del marco teorico: que aprobar la
autenticacion no resta riesgo (el BEC por nombre visible la aprueba) y que
fallarla si suma, mas cuanto mas conocido es el dominio que dice enviar.
"""

from __future__ import annotations

from antiphishing.engine.layer3_homograph import HomographLayer
from antiphishing.ingest.base import AuthResults

from tests.test_engine import ConocimientoFalso, contexto, correo


def _analizar(**kwargs):
    return HomographLayer().analyze(correo(**kwargs), contexto(ConocimientoFalso()))


def test_dominio_propio_que_falla_dmarc_es_falsificacion():
    resultado = _analizar(
        remitente="gerencia@andina.com.ar",
        nombre_visible="Gerencia",
        auth=AuthResults("fail", "none", "fail"),
    )
    assert resultado.has("AUTH_OWN_DOMAIN_SPOOF")
    assert resultado.score >= 0.9
    assert resultado.confidence == 1.0


def test_contraparte_que_falla_autenticacion():
    resultado = _analizar(auth=AuthResults("softfail", "none", "fail"))
    assert resultado.has("AUTH_COUNTERPART_FAIL")
    assert resultado.score >= 0.7


def test_dominio_desconocido_que_falla_dmarc_suma_sin_dominar():
    resultado = _analizar(
        remitente="ventas@proveedor-nuevo.com",
        nombre_visible="Ventas",
        auth=AuthResults("pass", "none", "fail"),
    )
    assert resultado.has("AUTH_DMARC_FAIL")
    assert 0.3 <= resultado.score < 0.7


def test_spf_fallido_con_dkim_valido_no_es_senal():
    # Reenvios y listas de correo rompen SPF con frecuencia; si DKIM firma bien
    # y DMARC no falla, el mensaje es autentico.
    resultado = _analizar(auth=AuthResults("fail", "pass", "pass"))
    assert not any(s.code.startswith("AUTH_") for s in resultado.signals)


def test_sin_registros_publicados_no_es_falla():
    resultado = _analizar(auth=AuthResults("none", "none", "none"))
    assert not any(s.code.startswith("AUTH_") for s in resultado.signals)


def test_aprobar_todo_no_resta_riesgo_al_nombre_visible_suplantado():
    conocimiento = ConocimientoFalso(
        nombres={"martin gomez": frozenset({"martin.gomez@andina.com.ar"})}
    )
    resultado = HomographLayer().analyze(
        correo(
            remitente="martin.gomez.andina@gmail.com",
            nombre_visible="Martin Gomez",
            auth=AuthResults("pass", "pass", "pass"),
        ),
        contexto(conocimiento),
    )
    assert resultado.has("DISPLAY_NAME_SPOOF")
    assert not any(s.code.startswith("AUTH_") for s in resultado.signals)
