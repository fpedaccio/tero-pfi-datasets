"""Tests de la anonimizacion de PII.

Cubren lo que la Seccion 3.4 del informe promete como requisito verificable:
que la PII se detecte, se reemplace por marcadores, se pueda reconstruir dentro
del tenant, y que el mapa de reconstruccion de un tenant sea ilegible para otro.
"""

from __future__ import annotations

import pytest
from antiphishing.preprocess.pii import (
    PIIAnonymizer,
    TenantVault,
    cbu_check_digits,
    cuit_check_digit,
    is_valid_cbu,
    is_valid_cuit,
    luhn_check_digit,
)

MASTER = "clave-maestra-de-prueba-no-usar-en-produccion"


# --------------------------------------------------------------------------- #
# Validadores
# --------------------------------------------------------------------------- #


def test_cuit_check_digit_conocido():
    # 30-71234567-1: digito verificador calculado a mano con los pesos de AFIP.
    assert cuit_check_digit("3071234567") == 1
    assert is_valid_cuit("30712345671")


def test_cuit_invalido_no_se_acepta():
    assert not is_valid_cuit("30712345670")
    assert not is_valid_cuit("123")
    assert not is_valid_cuit("abcdefghijk")


def test_cbu_round_trip_de_digitos_verificadores():
    bank_branch, account = "0170099", "1234567890123"
    dv1, dv2 = cbu_check_digits(bank_branch, account)
    cbu = f"{bank_branch}{dv1}{account}{dv2}"
    assert len(cbu) == 22
    assert is_valid_cbu(cbu)
    # Alterar un digito rompe la validacion.
    roto = cbu[:5] + ("9" if cbu[5] != "9" else "8") + cbu[6:]
    assert not is_valid_cbu(roto)


def test_luhn():
    # 4111111111111111 es el numero de prueba clasico de Visa.
    assert luhn_check_digit("411111111111111") == 1


# --------------------------------------------------------------------------- #
# Deteccion y anonimizacion
# --------------------------------------------------------------------------- #


@pytest.fixture
def anonymizer() -> PIIAnonymizer:
    return PIIAnonymizer(
        known_names=["Carla Gimenez", "Martin Bilbao"],
        known_emails=["carla.gimenez@andina.com.ar"],
    )


@pytest.fixture
def cbu_valido() -> str:
    dv1, dv2 = cbu_check_digits("0170099", "1234567890123")
    return f"0170099{dv1}1234567890123{dv2}"


def test_anonimiza_cbu_cuit_email_y_monto(anonymizer, cbu_valido):
    texto = (
        f"Hola Carla, te paso el CBU nuevo {cbu_valido} a nombre de la empresa, "
        f"CUIT 30-71234567-1. Transferir $ 1.450.000,00 y avisarme a "
        f"pagos@proveedor-arriba.com.ar. Tel +54 9 11 5555-4444."
    )
    result = anonymizer.anonymize(texto)

    # Ningun dato sensible sobrevive en el texto de salida.
    assert cbu_valido not in result.text
    assert "30-71234567-1" not in result.text
    assert "pagos@proveedor-arriba.com.ar" not in result.text
    assert "1.450.000" not in result.text
    assert "5555-4444" not in result.text

    # Los marcadores conservan el hecho de que esos datos existian: es la senal
    # que la capa 5 necesita para detectar un pedido de cambio de datos bancarios.
    assert "[CBU_1]" in result.text
    assert "[CUIT_1]" in result.text
    assert "[EMAIL_1]" in result.text
    assert "[MONTO_1]" in result.text
    assert "[TELEFONO_1]" in result.text
    assert result.counts["CBU"] == 1


def test_round_trip_reconstruye_el_texto_original(anonymizer, cbu_valido):
    texto = f"El CBU es {cbu_valido} y el CUIT 30-71234567-1."
    result = anonymizer.anonymize(texto)
    assert result.restore() == texto


def test_valor_repetido_comparte_marcador(anonymizer, cbu_valido):
    texto = f"CBU {cbu_valido}. Repito, el CBU es {cbu_valido}."
    result = anonymizer.anonymize(texto)
    # Un solo marcador para las dos apariciones: se conserva la correferencia.
    assert result.counts["CBU"] == 1
    assert result.text.count("[CBU_1]") == 2


def test_nombre_conocido_se_anonimiza(anonymizer):
    result = anonymizer.anonymize("Carla Gimenez aprobo el pago.")
    assert "Carla Gimenez" not in result.text
    assert "[NOMBRE_1]" in result.text


def test_nombre_en_saludo_se_anonimiza_sin_lista_previa():
    plain = PIIAnonymizer()
    result = plain.anonymize("Estimado Rodolfo Ferreyra: adjunto la factura.")
    assert "Rodolfo Ferreyra" not in result.text
    assert "[NOMBRE_1]" in result.text


def test_no_anonimiza_de_mas_entidades_utiles_para_el_modelo():
    """La marca del banco debe sobrevivir: es indicio de suplantacion.

    Anonimizar toda secuencia capitalizada degradaria la capa semantica, que
    necesita ver que el mensaje invoca a una entidad financiera.
    """
    plain = PIIAnonymizer()
    result = plain.anonymize("Su cuenta de Banco Nacion fue suspendida.")
    assert "Banco Nacion" in result.text


def test_numero_de_once_digitos_que_no_es_cuit_no_se_marca():
    plain = PIIAnonymizer()
    result = plain.anonymize("Numero de remito 12345678901 del deposito.")
    assert "[CUIT_1]" not in result.text
    assert "12345678901" in result.text


def test_texto_sin_pii_queda_intacto():
    plain = PIIAnonymizer()
    texto = "Confirmamos la reunion del martes a las diez."
    result = plain.anonymize(texto)
    assert result.text == texto
    assert not result.has_pii


def test_cbu_gana_sobre_tarjeta_en_solapamiento(cbu_valido):
    """Un CBU valido tambien matchea el patron de tarjeta: debe ganar el CBU."""
    plain = PIIAnonymizer()
    result = plain.anonymize(f"Transferir a {cbu_valido}")
    assert "[CBU_1]" in result.text
    assert "[TARJETA_1]" not in result.text


# --------------------------------------------------------------------------- #
# Boveda por tenant: aislamiento criptografico
# --------------------------------------------------------------------------- #


def test_vault_sella_y_abre_el_mapa():
    vault = TenantVault("tenant-andina", MASTER)
    mapping = {"[CBU_1]": "0170099812345678901237"}
    blob = vault.seal(mapping)
    assert b"0170099" not in blob  # el valor no queda en claro
    assert vault.unseal(blob) == mapping


def test_un_tenant_no_puede_abrir_el_mapa_de_otro():
    """Evidencia del aislamiento criptografico entre tenants."""
    andina = TenantVault("tenant-andina", MASTER)
    rivas = TenantVault("tenant-rivas", MASTER)
    blob = andina.seal({"[CBU_1]": "0170099812345678901237"})

    with pytest.raises(PermissionError):
        rivas.unseal(blob)


def test_vault_sin_datos_devuelve_vacio():
    vault = TenantVault("tenant-andina", MASTER)
    assert vault.unseal(None) == {}
    assert vault.unseal(b"") == {}


def test_vault_exige_tenant():
    with pytest.raises(ValueError):
        TenantVault("", MASTER)


def test_un_telefono_no_se_enmascara_como_cuit():
    """Un telefono argentino no puede salir etiquetado como CUIT.

    El CUIT se busca probando cada ventana de once digitos y validando el digito
    verificador, que acepta una de cada once secuencias al azar. En los trece
    digitos de un telefono eso ocurre seguido, y como CUIT tiene mas prioridad
    que TELEFONO el telefono salia partido: `Tel +[CUIT_1]10`.

    Pasaba en la pantalla de Privacidad, que es justamente la que se muestra
    como evidencia de la garantia de anonimizacion.
    """
    anonimizador = PIIAnonymizer()
    resultado = anonimizador.anonymize("Tel +54 9 11 4788-2210")

    assert resultado.text == "Tel [TELEFONO_1]"
    assert resultado.counts == {"TELEFONO": 1}
    assert "CUIT" not in resultado.text


def test_un_cuit_de_verdad_sigue_detectandose_junto_a_un_telefono():
    """La regla descarta solo lo que esta **contenido** en un telefono.

    Un CUIT escrito aparte se sigue enmascarando como CUIT: lo que se corrigio
    es la coincidencia adentro del telefono, no la deteccion de CUIT.
    """
    anonimizador = PIIAnonymizer()
    resultado = anonimizador.anonymize(
        "CUIT: 30-68822991-6 y el telefono es +54 9 11 4788-2210"
    )

    assert "[CUIT_1]" in resultado.text
    assert "[TELEFONO_1]" in resultado.text
    assert resultado.counts["CUIT"] == 1
    assert resultado.counts["TELEFONO"] == 1
