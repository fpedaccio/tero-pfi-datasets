"""Deteccion y anonimizacion de informacion personal identificable.

Esta es la primera de las dos garantias que la Seccion 3.4 del informe declara
como "requisitos verificables": ningun texto con PII abandona el perimetro del
tenant. El texto que la capa 5 evalua, y el que eventualmente viaja a un modelo
de lenguaje remoto, es el de salida de este modulo.

Dos decisiones que merecen justificacion:

**Marcadores semanticos, no borrado.** Un CBU se reemplaza por ``[CBU_1]``, no
se elimina. El marcador conserva el hecho de que el mensaje contiene un CBU
-que es exactamente la senal que la capa semantica necesita para detectar un
pedido de cambio de datos bancarios- mientras oculta el valor. Borrar destruiria
la senal; enmascarar la preserva.

**Deteccion conservadora de nombres.** Se anonimizan los nombres conocidos del
tenant y los que aparecen en formulas de saludo, no toda secuencia
capitalizada. Anonimizar de mas degrada al clasificador: si "Banco Nacion" se
volviera ``[NOMBRE_1]``, la capa 5 perderia el indicio de suplantacion de una
entidad financiera. La precision de la anonimizacion y la del detector tiran en
sentidos opuestos, y este es el punto de equilibrio elegido.
"""

from __future__ import annotations

import base64
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# --------------------------------------------------------------------------- #
# Validadores de identificadores argentinos.
# Se validan de verdad (no solo por forma) para no marcar como CUIT cualquier
# secuencia de once digitos: un numero de factura no es un CUIT, y un falso
# positivo aca degrada el texto que ve el modelo.
# --------------------------------------------------------------------------- #

_CUIT_WEIGHTS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_CBU_BLOCK1_WEIGHTS = (7, 1, 3, 9, 7, 1, 3)
_CBU_BLOCK2_WEIGHTS = (3, 9, 7, 1, 3, 9, 7, 1, 3, 9, 7, 1, 3)


def cuit_check_digit(first_ten: str) -> int:
    """Digito verificador de un CUIT/CUIL a partir de sus primeros 10 digitos."""
    total = sum(int(d) * w for d, w in zip(first_ten, _CUIT_WEIGHTS, strict=True))
    dv = 11 - (total % 11)
    if dv == 11:
        return 0
    if dv == 10:
        return 9
    return dv


def is_valid_cuit(digits: str) -> bool:
    if len(digits) != 11 or not digits.isdigit():
        return False
    return cuit_check_digit(digits[:10]) == int(digits[10])


def cbu_check_digits(bank_branch: str, account: str) -> tuple[int, int]:
    """Digitos verificadores de un CBU.

    ``bank_branch`` son los 7 digitos de banco+sucursal y ``account`` los 13
    digitos de cuenta. Devuelve (dv1, dv2), que completan los 22 digitos.
    """
    total1 = sum(int(d) * w for d, w in zip(bank_branch, _CBU_BLOCK1_WEIGHTS, strict=True))
    dv1 = (10 - (total1 % 10)) % 10
    total2 = sum(int(d) * w for d, w in zip(account, _CBU_BLOCK2_WEIGHTS, strict=True))
    dv2 = (10 - (total2 % 10)) % 10
    return dv1, dv2


def is_valid_cbu(digits: str) -> bool:
    if len(digits) != 22 or not digits.isdigit():
        return False
    dv1, dv2 = cbu_check_digits(digits[:7], digits[8:21])
    return dv1 == int(digits[7]) and dv2 == int(digits[21])


def luhn_check_digit(payload: str) -> int:
    """Digito de Luhn para un numero de tarjeta sin su ultimo digito."""
    total = 0
    for index, char in enumerate(reversed(payload)):
        digit = int(char)
        if index % 2 == 0:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return (10 - (total % 10)) % 10


def is_valid_card(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    return luhn_check_digit(digits[:-1]) == int(digits[-1])


# --------------------------------------------------------------------------- #
# Patrones
# --------------------------------------------------------------------------- #

EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b", re.UNICODE)

# Corrida de digitos con separadores arbitrarios intercalados.
#
# Los identificadores numericos NO se buscan con un patron rigido por formato.
# La version anterior exigia formas concretas -el CBU como 8+14 con un solo
# separador- y eso dejaba pasar la forma con la que los bancos, los resumenes de
# homebanking y los correos reales escriben un CBU: en bloques de cuatro
# (2850 5909 4000 0012 3456 72). El resultado era una fuga silenciosa: el CBU no
# se detectaba, salia en claro hacia la inferencia remota, y la pantalla de
# privacidad informaba "este mensaje no contenia informacion personal". Peor aun,
# el patron de telefono se comia los primeros doce digitos y el panel reportaba un
# telefono inexistente sobre un mensaje que contenia un CBU.
#
# Ahora se localizan corridas de digitos con cualquier separador y se recorren sus
# ventanas del largo esperado, aceptando solo las que **validan el digito
# verificador**. El checksum es el filtro: es lo que mantiene los falsos positivos
# bajos sin tener que anticipar cada forma de escritura.
_DIGIT_RUN_RE = re.compile(r"\d(?:[\d\s.\-]*\d)?")

# CUIT y CBU se resuelven por corrida validada; el patron con guiones se conserva
# solo para la forma canonica, que es la mas rapida de reconocer.
CUIT_RE = re.compile(r"\b(\d{2})[-.\s]?(\d{8})[-.\s]?(\d)\b")

# Alias CVU: solo con contexto explicito, porque su forma es demasiado generica
# para detectarlo por si sola sin arrasar con palabras comunes.
ALIAS_RE = re.compile(
    r"\b(?:alias|alias\s+cvu|cvu)\s*(?:es|:|=)?\s*([a-z0-9]+(?:\.[a-z0-9]+){1,3})\b",
    re.IGNORECASE,
)

# Telefonos argentinos: exige prefijo internacional, un 0 inicial o parentesis,
# para no confundir con numeros de factura o importes.
PHONE_RE = re.compile(
    r"(?:\+54\s?9?\s?\d{2,4}[\s.-]?\d{3,4}[\s.-]?\d{4}"
    r"|\(0?\d{2,4}\)\s?\d{3,4}[\s.-]?\d{4}"
    r"|\b0\d{2,4}[\s.-]\d{3,4}[\s.-]?\d{4}\b)"
)

# Telefono precedido por palabra clave (cubre formas cortas sin prefijo).
PHONE_CONTEXT_RE = re.compile(
    r"(?:tel(?:efono)?|cel(?:ular)?|whats?app|wsp|movil)\s*(?::|nro\.?|n°)?\s*"
    r"(\+?\d[\d\s.-]{7,16}\d)",
    re.IGNORECASE,
)

CARD_RE = re.compile(r"\b(?:\d{4}[\s-]?){3}\d{1,4}\b")

IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")

DNI_RE = re.compile(
    r"\b(?:dni|documento|d\.n\.i\.?)\s*(?::|nro\.?|n°)?\s*"
    r"(\d{1,2}\.?\d{3}\.?\d{3})\b",
    re.IGNORECASE,
)

# Importes: preserva el hecho de que hay un monto, oculta la cifra.
AMOUNT_RE = re.compile(
    r"(?:(?:AR\$|U\$S|US\$|USD|ARS|EUR|\$)\s?\d{1,3}(?:[.\s]\d{3})*(?:,\d{1,2})?"
    r"|\b\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?\s?(?:pesos|dolares|USD|ARS)\b)",
    re.IGNORECASE,
)

# Formulas de saludo y despedida: la posicion delata que lo que sigue es un
# nombre propio, sin necesidad de un modelo de entidades nombradas.
GREETING_NAME_RE = re.compile(
    r"(?:hola|estimad[oa]s?|querid[oa]|sr\.?|sra\.?|srta\.?|don|dona|ing\.?|lic\.?|dr\.?|dra\.?|"
    r"buen(?:os|as)\s+(?:dias|tardes|noches))\s+"
    r"([A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,}(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,}){0,2})",
    re.IGNORECASE | re.UNICODE,
)

# Prioridad: mas especifico primero. Ante solapamiento gana el de menor indice.
_PRIORITY = (
    "CBU",
    "CUIT",
    "TARJETA",
    "IBAN",
    "EMAIL",
    "ALIAS",
    "TELEFONO",
    "DNI",
    "MONTO",
    "NOMBRE",
)


@dataclass(frozen=True, slots=True)
class PIIMatch:
    kind: str
    start: int
    end: int
    value: str

    @property
    def length(self) -> int:
        return self.end - self.start


def find_validated_runs(
    text: str,
    kind: str,
    length: int,
    validator,
) -> list[PIIMatch]:
    """Busca identificadores numericos por corrida de digitos y checksum.

    Recorre las corridas de digitos del texto -admitiendo espacios, puntos y
    guiones como separadores-, y dentro de cada una prueba todas las ventanas de
    ``length`` digitos, aceptando las que ``validator`` da por validas.

    Es independiente del formato de escritura, que es el punto: un CBU es un CBU
    escrito corrido, en bloques de cuatro, en 8+14 o con guiones. El digito
    verificador hace de filtro, asi que no hace falta enumerar las formas.

    Devuelve como maximo una coincidencia por corrida, la primera que valida.
    """
    matches: list[PIIMatch] = []

    for run in _DIGIT_RUN_RE.finditer(text):
        raw = run.group(0)
        positions = [run.start() + i for i, ch in enumerate(raw) if ch.isdigit()]
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) < length:
            continue

        for offset in range(len(digits) - length + 1):
            if not validator(digits[offset : offset + length]):
                continue
            # Se acota el tramo a los caracteres del identificador, no a la
            # corrida entera: la corrida puede abarcar tambien el numero que
            # venga a continuacion en la misma oracion.
            start = positions[offset]
            end = positions[offset + length - 1] + 1
            matches.append(PIIMatch(kind, start, end, text[start:end]))
            break

    return matches


@dataclass(frozen=True, slots=True)
class AnonymizationResult:
    """Texto anonimizado junto con el mapa que permite reconstruirlo."""

    text: str
    mapping: Mapping[str, str] = field(default_factory=dict)
    counts: Mapping[str, int] = field(default_factory=dict)

    @property
    def has_pii(self) -> bool:
        return bool(self.mapping)

    def restore(self, text: str | None = None) -> str:
        """Vuelve a poner los valores originales en el lugar de los marcadores.

        Se usa para armar la explicacion que ve el usuario, que si puede
        contener PII porque nunca sale del tenant.
        """
        target = self.text if text is None else text
        # De marcador mas largo a mas corto, para que [EMAIL_10] no sea
        # parcialmente reemplazado por la regla de [EMAIL_1].
        for marker in sorted(self.mapping, key=len, reverse=True):
            target = target.replace(marker, self.mapping[marker])
        return target


class PIIAnonymizer:
    """Detecta PII y la reemplaza por marcadores semanticos estables.

    El mismo valor recibe siempre el mismo marcador dentro de un texto, de modo
    que las correferencias se conservan: si el remitente menciona dos veces el
    mismo CBU, el modelo sigue viendo que es el mismo.
    """

    def __init__(
        self,
        known_names: Iterable[str] = (),
        known_emails: Iterable[str] = (),
    ) -> None:
        self._known_emails = {e.lower() for e in known_emails if e}
        names = [n.strip() for n in known_names if n and len(n.strip()) > 2]
        # Mas largos primero: "Juan Carlos Perez" antes que "Juan".
        self._known_names = sorted(set(names), key=len, reverse=True)
        self._names_re = self._build_names_re(self._known_names)

    @staticmethod
    def _build_names_re(names: list[str]) -> re.Pattern[str] | None:
        if not names:
            return None
        alternatives = "|".join(re.escape(n) for n in names)
        return re.compile(rf"\b(?:{alternatives})\b", re.IGNORECASE | re.UNICODE)

    # -- deteccion -------------------------------------------------------- #

    def detect(self, text: str) -> list[PIIMatch]:
        """Devuelve las coincidencias de PII, ya resueltos los solapamientos."""
        if not text:
            return []
        found: list[PIIMatch] = []

        # CBU y CUIT se buscan por corrida de digitos validada, para no depender
        # de como esten escritos los separadores. El orden importa poco porque
        # _resolve_overlaps prioriza por especificidad, pero se listan de mas
        # especifico a menos.
        found.extend(find_validated_runs(text, "CBU", 22, is_valid_cbu))
        found.extend(find_validated_runs(text, "CUIT", 11, is_valid_cuit))

        # Se conserva ademas el patron canonico de CUIT con separadores: cubre el
        # caso en que el CUIT aparezca pegado a otro numero y la ventana de la
        # corrida elija el tramo equivocado.
        for m in CUIT_RE.finditer(text):
            digits = f"{m.group(1)}{m.group(2)}{m.group(3)}"
            if is_valid_cuit(digits):
                found.append(PIIMatch("CUIT", m.start(), m.end(), m.group(0)))

        # Las tarjetas se buscan con estructura de grupos y no por corrida libre:
        # Luhn acepta una de cada diez secuencias al azar, asi que barrer todas las
        # ventanas de 13 a 19 digitos produciria falsos positivos sobre numeros de
        # factura y de remito. Exigir la forma de tarjeta acota eso.
        for m in CARD_RE.finditer(text):
            digits = re.sub(r"\D", "", m.group(0))
            if is_valid_card(digits):
                found.append(PIIMatch("TARJETA", m.start(), m.end(), m.group(0)))

        for m in IBAN_RE.finditer(text):
            found.append(PIIMatch("IBAN", m.start(), m.end(), m.group(0)))

        for m in EMAIL_RE.finditer(text):
            found.append(PIIMatch("EMAIL", m.start(), m.end(), m.group(0)))

        for m in ALIAS_RE.finditer(text):
            found.append(PIIMatch("ALIAS", m.start(1), m.end(1), m.group(1)))

        for m in PHONE_RE.finditer(text):
            found.append(PIIMatch("TELEFONO", m.start(), m.end(), m.group(0)))

        for m in PHONE_CONTEXT_RE.finditer(text):
            found.append(PIIMatch("TELEFONO", m.start(1), m.end(1), m.group(1)))

        for m in DNI_RE.finditer(text):
            found.append(PIIMatch("DNI", m.start(1), m.end(1), m.group(1)))

        for m in AMOUNT_RE.finditer(text):
            found.append(PIIMatch("MONTO", m.start(), m.end(), m.group(0)))

        if self._names_re is not None:
            for m in self._names_re.finditer(text):
                found.append(PIIMatch("NOMBRE", m.start(), m.end(), m.group(0)))

        for m in GREETING_NAME_RE.finditer(text):
            found.append(PIIMatch("NOMBRE", m.start(1), m.end(1), m.group(1)))

        return self._resolve_overlaps(self._drop_inside_phones(found))

    @staticmethod
    def _drop_inside_phones(matches: list[PIIMatch]) -> list[PIIMatch]:
        """Descarta los numeros que caen **adentro** de un telefono reconocido.

        Sin esto, `Tel +54 9 11 4788-2210` sale enmascarado como `+[CUIT_1]10`:
        mal etiquetado y encima partido por la mitad.

        La causa es una coincidencia aritmetica. El CUIT se busca por corrida de
        digitos validada, o sea probando cada ventana de once digitos; el digito
        verificador acepta una de cada once secuencias al azar, asi que en los
        trece digitos de un telefono argentino aparece una ventana valida bastante
        seguido. Y como `_PRIORITY` pone CUIT por encima de TELEFONO -que es lo
        correcto cuando los dos compiten por el mismo tramo- esa coincidencia le
        ganaba al telefono entero.

        La regla que lo desempata no es la prioridad sino la **contencion**: si un
        numero esta contenido por completo dentro de un telefono, el telefono es la
        lectura buena. El telefono no se reconoce por aritmetica sino por
        estructura -el prefijo `+54`, el codigo de area entre parentesis, o una
        palabra como "Tel:" delante-, y esa evidencia vale mas que un digito
        verificador que da por azar.

        Solo se descartan los tipos que se resuelven por corrida de digitos (CUIT,
        DNI, TARJETA). Un CBU tiene veintidos digitos y no entra en un telefono; un
        email o un monto adentro de un telefono serian un error distinto.
        """
        phones = [m for m in matches if m.kind == "TELEFONO"]
        if not phones:
            return matches

        por_corrida = {"CUIT", "DNI", "TARJETA"}
        return [
            m
            for m in matches
            if not (
                m.kind in por_corrida
                and any(p.start <= m.start and m.end <= p.end for p in phones)
            )
        ]

    @staticmethod
    def _resolve_overlaps(matches: list[PIIMatch]) -> list[PIIMatch]:
        """Ante solapamiento gana el tipo mas especifico y, a igual tipo, el mas largo.

        Importa porque un CBU valido tambien matchea como tarjeta, y un email
        contiene secuencias que parecen nombres.
        """

        def sort_key(m: PIIMatch) -> tuple[int, int, int]:
            priority = _PRIORITY.index(m.kind) if m.kind in _PRIORITY else len(_PRIORITY)
            return (priority, -m.length, m.start)

        accepted: list[PIIMatch] = []
        for candidate in sorted(matches, key=sort_key):
            if any(candidate.start < a.end and a.start < candidate.end for a in accepted):
                continue
            accepted.append(candidate)
        return sorted(accepted, key=lambda m: m.start)

    # -- anonimizacion ---------------------------------------------------- #

    def anonymize(self, text: str) -> AnonymizationResult:
        """Reemplaza la PII por marcadores y devuelve el mapa de reconstruccion."""
        if not text:
            return AnonymizationResult(text="", mapping={}, counts={})

        matches = self.detect(text)
        if not matches:
            return AnonymizationResult(text=text, mapping={}, counts={})

        mapping: dict[str, str] = {}
        # Valor normalizado -> marcador, para que repeticiones compartan marcador.
        assigned: dict[tuple[str, str], str] = {}
        counters: dict[str, int] = {}

        pieces: list[str] = []
        cursor = 0
        for match in matches:
            key = (match.kind, self._normalize_value(match.kind, match.value))
            marker = assigned.get(key)
            if marker is None:
                counters[match.kind] = counters.get(match.kind, 0) + 1
                marker = f"[{match.kind}_{counters[match.kind]}]"
                assigned[key] = marker
                mapping[marker] = match.value
            pieces.append(text[cursor : match.start])
            pieces.append(marker)
            cursor = match.end
        pieces.append(text[cursor:])

        counts = {kind: total for kind, total in counters.items()}
        return AnonymizationResult(text="".join(pieces), mapping=mapping, counts=counts)

    @staticmethod
    def _normalize_value(kind: str, value: str) -> str:
        """Normaliza para que dos escrituras del mismo dato compartan marcador."""
        if kind in {"CBU", "CUIT", "TARJETA", "TELEFONO", "DNI"}:
            return re.sub(r"\D", "", value)
        if kind == "NOMBRE":
            stripped = unicodedata.normalize("NFKD", value.lower())
            return "".join(c for c in stripped if not unicodedata.combining(c))
        return value.lower().strip()


# --------------------------------------------------------------------------- #
# Boveda por tenant
# --------------------------------------------------------------------------- #

_HKDF_SALT = b"antiphishing-pii-v1"


class TenantVault:
    """Cifra el mapa de reconstruccion con una clave propia de cada tenant.

    La clave se deriva por HKDF de la clave maestra y del identificador del
    tenant, asi que no hay una sola clave que abra todos los buzones: es el
    aislamiento criptografico que acompana al aislamiento logico de la
    Seccion 3.4.
    """

    def __init__(self, tenant_id: str, master_key: str) -> None:
        if not tenant_id:
            raise ValueError("tenant_id es obligatorio para derivar la clave")
        self.tenant_id = tenant_id
        self._fernet = Fernet(self._derive_key(master_key, tenant_id))

    @staticmethod
    def _derive_key(master_key: str, tenant_id: str) -> bytes:
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=_HKDF_SALT,
            info=tenant_id.encode("utf-8"),
        )
        return base64.urlsafe_b64encode(hkdf.derive(master_key.encode("utf-8")))

    def seal(self, mapping: Mapping[str, str]) -> bytes:
        """Cifra el mapa marcador -> valor original."""
        payload = json.dumps(dict(mapping), ensure_ascii=False).encode("utf-8")
        return self._fernet.encrypt(payload)

    def unseal(self, blob: bytes | None) -> dict[str, str]:
        """Descifra el mapa. Devuelve vacio si no hay nada guardado."""
        if not blob:
            return {}
        try:
            return json.loads(self._fernet.decrypt(blob).decode("utf-8"))
        except InvalidToken as exc:
            # Pasa si se intenta abrir el mapa de otro tenant: es el
            # comportamiento buscado, no un error a silenciar.
            raise PermissionError(
                f"el mapa de PII no pertenece al tenant {self.tenant_id}"
            ) from exc
