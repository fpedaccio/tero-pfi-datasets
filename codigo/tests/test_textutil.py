"""Tests de las utilidades de texto compartidas.

Son primitivas que usan tres capas distintas, asi que un error aca se propaga sin
que se note: por eso tienen sus propios tests en lugar de quedar cubiertas de
refilon por los de las capas.
"""

from __future__ import annotations

from antiphishing.textutil import (
    damerau_levenshtein,
    extract_signature,
    jaccard,
    normalize_name,
    word_shingles,
)

# --------------------------------------------------------------------------- #
# Extraccion de firma
# --------------------------------------------------------------------------- #

CUERPO_CON_FIRMA = """Buen dia,

Les confirmamos que el remito 48213 sale del deposito el jueves por la manana.
Van doce bultos en total.

Cualquier cosa me escriben.

Saludos,
Rodolfo Ferreyra
Administracion de ventas
Arriba Insumos SRL"""


def test_extrae_el_bloque_de_firma_del_final():
    firma = extract_signature(CUERPO_CON_FIRMA)

    assert "Rodolfo Ferreyra" in firma
    assert "Arriba Insumos SRL" in firma
    # No debe arrastrar el cuerpo del mensaje.
    assert "remito 48213" not in firma
    assert "Cualquier cosa" not in firma


def test_dos_mensajes_del_mismo_remitente_comparten_firma():
    """Regresion del defecto que generaba falsos positivos en la capa 1.

    La version anterior tomaba las ultimas lineas no vacias sin exigir separacion,
    asi que en un cuerpo corto devolvia el mensaje entero como si fuera la firma.
    Dos mensajes distintos del mismo remitente comparaban entonces como "la firma
    cambio", cuando lo que habia cambiado era el texto.
    """
    primero = """Buen dia,

Adjuntamos la factura del mes con vencimiento a treinta dias.

Saludos,
Rodolfo Ferreyra
Arriba Insumos SRL"""

    segundo = """Hola, como estan.

Les aviso que hay una demora de dos dias en el pedido por falta de stock.

Saludos,
Rodolfo Ferreyra
Arriba Insumos SRL"""

    similitud = jaccard(
        word_shingles(extract_signature(primero)),
        word_shingles(extract_signature(segundo)),
    )
    assert similitud > 0.9, f"la misma firma deberia comparar casi identica, dio {similitud:.2f}"


def test_firma_distinta_si_se_detecta():
    """El caso que la capa 1 debe seguir detectando: la firma realmente cambio."""
    original = """Buen dia,

Adjuntamos la factura del mes.

Saludos,
Rodolfo Ferreyra
Arriba Insumos SRL"""

    suplantado = """Buen dia,

Adjuntamos la factura del mes.

Atentamente,
Departamento de Cobranzas Internacional"""

    similitud = jaccard(
        word_shingles(extract_signature(original)),
        word_shingles(extract_signature(suplantado)),
    )
    assert similitud < 0.3


def test_sin_bloque_separado_no_inventa_firma():
    """Preferir el silencio a una comparacion sin sentido."""
    # Todo el mensaje en un solo bloque, sin linea en blanco antes del cierre.
    assert extract_signature("Hola, te confirmo el pedido. Saludos, Juan") == ""


def test_mensaje_que_es_solo_firma_no_cuenta():
    assert extract_signature("Rodolfo Ferreyra\nArriba Insumos SRL") == ""


def test_bloque_final_demasiado_largo_no_es_firma():
    cuerpo = "Introduccion.\n\n" + "\n".join(f"linea {i} del cierre" for i in range(12))
    assert extract_signature(cuerpo) == ""


def test_cuerpo_vacio():
    assert extract_signature("") == ""
    assert extract_signature(None) == ""  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Distancia de edicion
# --------------------------------------------------------------------------- #


def test_damerau_levenshtein_casos_conocidos():
    assert damerau_levenshtein("arriba", "arriba") == 0
    # Sustitucion simple: el ataque homografico principal del buzon.
    assert damerau_levenshtein("arriba", "ariiba") == 1
    # Transposicion: cuenta como una sola edicion, que es el aporte de Damerau.
    assert damerau_levenshtein("proveedor", "porveedor") == 1
    assert damerau_levenshtein("", "abc") == 3
    assert damerau_levenshtein("abc", "") == 3


def test_la_transposicion_cuenta_una_sola_edicion():
    """Es la razon de usar Damerau y no Levenshtein clasico.

    Los dominios de ataque suelen ser permutaciones de dos caracteres adyacentes,
    y Levenshtein clasico las cuenta como dos ediciones, con lo que quedarian
    fuera del umbral de deteccion.
    """
    assert damerau_levenshtein("andina", "adnina") == 1


# --------------------------------------------------------------------------- #
# Normalizacion
# --------------------------------------------------------------------------- #


def test_normalize_name_ignora_acentos_puntuacion_y_mayusculas():
    assert normalize_name("Dr. Martín Bilbao") == "dr martin bilbao"
    assert normalize_name("MARTIN   BILBAO") == "martin bilbao"
    assert normalize_name("Giménez") == normalize_name("Gimenez")
    assert normalize_name("") == ""


def test_jaccard_conjuntos_vacios():
    # Dos mensajes sin firma no deben reportar "firma distinta".
    assert jaccard([], []) == 1.0
    assert jaccard(["a"], []) == 0.0


def test_word_shingles_no_guarda_el_texto_en_claro():
    """Se guardan hashes: la firma trae nombre, cargo y telefono."""
    firma = "Rodolfo Ferreyra\nTel (011) 4310-8890"
    shingles = word_shingles(firma)

    assert shingles
    for shingle in shingles:
        assert "rodolfo" not in shingle
        assert "4310" not in shingle
        assert len(shingle) == 16  # hash truncado
