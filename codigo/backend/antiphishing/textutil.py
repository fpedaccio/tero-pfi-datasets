"""Utilidades de texto compartidas por varias capas.

Viven aparte porque tres capas distintas necesitan las mismas primitivas y
duplicarlas haria que, por ejemplo, la normalizacion de nombres de la capa 3
divergiera silenciosamente de la que usa el repositorio para indexarlos.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable

_WHITESPACE_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^\w\s]", re.UNICODE)


def strip_accents(text: str) -> str:
    """Quita diacriticos: 'Gimenez' y 'Giménez' deben comparar igual."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_name(name: str) -> str:
    """Forma canonica de un nombre propio para comparacion.

    Minusculas, sin acentos, sin puntuacion y con espacios colapsados. Es la
    clave con la que se indexan los nombres visibles conocidos del tenant, de
    modo que 'Dr. Martín Bilbao' y 'martin bilbao' coincidan.
    """
    if not name:
        return ""
    cleaned = _NON_ALNUM_RE.sub(" ", strip_accents(name).lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def normalize_whitespace(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def word_shingles(text: str, size: int = 3) -> frozenset[str]:
    """N-gramas de palabras, hasheados, para comparar firmas de correo.

    Se guardan los hashes y no el texto: la firma de un remitente suele traer
    nombre, cargo y telefono, y no hay razon para persistir eso en claro cuando
    lo unico que se necesita es medir similitud.
    """
    words = normalize_name(text).split()
    if len(words) < size:
        return frozenset({_hash(" ".join(words))} if words else set())
    return frozenset(_hash(" ".join(words[i : i + size])) for i in range(len(words) - size + 1))


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    """Similitud de Jaccard entre dos conjuntos. 1.0 si ambos estan vacios."""
    a, b = set(left), set(right)
    if not a and not b:
        return 1.0
    union = a | b
    return len(a & b) / len(union) if union else 1.0


def containment(subset: Iterable[str], universe: Iterable[str]) -> float:
    """Que fraccion de ``subset`` esta contenida en ``universe``. 1.0 si vacio.

    Es la medida correcta para comparar la firma de un mensaje contra el perfil
    historico de su remitente, y usar Jaccard ahi fue un error con consecuencias
    observables.

    La comparacion es **asimetrica**: el perfil es la union de todas las firmas que
    ese remitente uso alguna vez -si cambio de cargo, de telefono o de razon
    social, estan todas-, mientras que el mensaje actual trae una sola. Con
    Jaccard, una firma de un shingle contra un perfil de noventa y seis da 0,01
    aunque el shingle este entre los noventa y seis, y la capa 1 emitia "la firma
    cambio" sobre correo perfectamente legitimo.

    La pregunta que la capa quiere hacer no es "son iguales estos dos conjuntos"
    sino "esta firma se parece a alguna que este remitente ya uso", y eso es
    contencion, no similitud.
    """
    a, b = set(subset), set(universe)
    if not a:
        return 1.0
    return len(a & b) / len(a)


def extract_signature(body: str, max_lines: int = 6) -> str:
    """Extrae el bloque de firma: el tramo final que sigue a la ultima linea vacia.

    La version anterior tomaba directamente las ultimas ``max_lines`` no vacias, y
    eso tenia un defecto que producia falsos positivos: en un cuerpo de tres
    lineas devolvia **el cuerpo entero** como si fuera la firma. Entonces dos
    mensajes distintos del mismo remitente comparaban como "la firma cambio",
    cuando lo que cambio era el texto del mensaje.

    Ahora se exige que la firma sea lo que parece una firma: un bloque corto al
    final, separado del cuerpo por una linea vacia, con suficiente contenido antes.
    Si no se puede aislar tal bloque se devuelve cadena vacia, y la capa 1
    simplemente no evalua la firma en ese mensaje. Preferir el silencio a una
    comparacion sin sentido.
    """
    if not body:
        return ""

    lines = [ln.rstrip() for ln in body.splitlines()]
    # Se recorre desde el final buscando la ultima linea vacia que deje detras un
    # bloque corto.
    trailing: list[str] = []
    for line in reversed(lines):
        if not line.strip():
            if trailing:
                break
            continue  # se ignoran las lineas vacias del final
        trailing.append(line.strip())
        if len(trailing) > max_lines:
            # El bloque final es demasiado largo para ser una firma.
            return ""

    if not trailing:
        return ""

    signature_lines = list(reversed(trailing))
    # Debe quedar cuerpo antes de la firma: si el mensaje es solo la firma, no hay
    # nada que comparar y se declara sin firma.
    body_lines = [ln for ln in lines if ln.strip()]
    if len(body_lines) - len(signature_lines) < 2:
        return ""

    return "\n".join(signature_lines)


def damerau_levenshtein(left: str, right: str) -> int:
    """Distancia de edicion con transposiciones.

    Se incluye la transposicion porque los dominios de ataque suelen ser
    permutaciones de dos caracteres adyacentes ('arriba' -> 'ariba',
    'proveedor' -> 'porveedor'), que Levenshtein clasico cuenta como dos
    ediciones y esta variante como una sola.
    """
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)

    rows, cols = len(left) + 1, len(right) + 1
    matrix = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        matrix[i][0] = i
    for j in range(cols):
        matrix[0][j] = j

    for i in range(1, rows):
        for j in range(1, cols):
            cost = 0 if left[i - 1] == right[j - 1] else 1
            matrix[i][j] = min(
                matrix[i - 1][j] + 1,  # borrado
                matrix[i][j - 1] + 1,  # insercion
                matrix[i - 1][j - 1] + cost,  # sustitucion
            )
            if i > 1 and j > 1 and left[i - 1] == right[j - 2] and left[i - 2] == right[j - 1]:
                matrix[i][j] = min(matrix[i][j], matrix[i - 2][j - 2] + cost)

    return matrix[-1][-1]
