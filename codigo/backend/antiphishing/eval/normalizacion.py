"""Normalización defensiva del texto antes del análisis (ensayo de evasión).

Deshace tres técnicas de ofuscación que no cambian lo que el lector ve: los caracteres
invisibles de formato (ancho cero y similares), las variantes de compatibilidad Unicode
(letras de ancho completo, ligaduras) y los homóglifos cirílicos y griegos que se
confunden con letras latinas. El texto normalizado solo alimenta al análisis: lo que se
muestra al usuario sigue siendo el original.
"""

from __future__ import annotations

import unicodedata

_CONFUSABLES = str.maketrans({
    # cirílico
    "а": "a", "е": "e", "о": "o", "с": "c", "р": "p", "х": "x", "у": "y", "і": "i", "ј": "j",
    "ѕ": "s", "ԁ": "d", "һ": "h", "ӏ": "l", "ԛ": "q", "ԝ": "w",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "Х": "X", "У": "Y", "І": "I", "Ј": "J", "Ѕ": "S",
    # griego
    "α": "a", "ο": "o", "ε": "e", "ρ": "p", "ν": "v", "τ": "t", "ι": "i", "κ": "k", "χ": "x",
    "υ": "u",
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N",
    "Ο": "O", "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
})


def normalizar_texto(texto: str) -> str:
    """Devuelve el texto sin caracteres de formato, en forma NFKC y sin homóglifos."""
    texto = unicodedata.normalize("NFKC", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Cf")
    return texto.translate(_CONFUSABLES)
