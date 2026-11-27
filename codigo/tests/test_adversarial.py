"""Tests de las perturbaciones del ensayo de evasion y de su normalizacion.

El informe reporta conteos que tienen que poder reproducirse: si una perturbacion
dependiera del azar sin semilla, dos corridas del ensayo darian numeros distintos.
"""

from __future__ import annotations

import pytest
from antiphishing.eval.normalizacion import normalizar_texto
from antiphishing.eval.perturbaciones import PERTURBACIONES, homoglifos

TEXTO = (
    "Estimado cliente: su cuenta bancaria fue suspendida. Para evitar el bloqueo "
    "debe verificar su contraseña de inmediato en https://banco-seguro.example.com/login "
    "y transferir el pago pendiente al CBU 0170099220000067797370. Atentamente, "
    "Mesa de Ayuda PYME."
)


@pytest.mark.parametrize("clave", sorted(PERTURBACIONES))
def test_cada_perturbacion_es_determinista(clave):
    fn = PERTURBACIONES[clave]
    assert fn(TEXTO) == fn(TEXTO)


@pytest.mark.parametrize("clave", sorted(PERTURBACIONES))
def test_cada_perturbacion_cambia_el_texto_de_ejemplo(clave):
    assert PERTURBACIONES[clave](TEXTO) != TEXTO


def test_la_normalizacion_deshace_los_homoglifos():
    perturbado = homoglifos(TEXTO)

    assert perturbado != TEXTO
    assert normalizar_texto(perturbado) == TEXTO


def test_la_normalizacion_deshace_el_ancho_cero():
    assert normalizar_texto(PERTURBACIONES["ancho_cero"](TEXTO)) == TEXTO


def test_las_direcciones_web_no_se_alteran():
    url = "https://banco-seguro.example.com/login"
    for clave in ("ancho_cero", "homoglifos", "leet", "sinonimos"):
        assert url in PERTURBACIONES[clave](TEXTO), clave
