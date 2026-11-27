"""Capa 3 · Dominios homograficos y suplantacion de identidad visual.

Compara el dominio remitente contra los dominios legitimos del tenant y de sus
contrapartes frecuentes, computando distancias de edicion y equivalencias
visuales Unicode (Seccion 3.2 del informe).

Es la capa con mejor relacion valor/costo de todo el motor, por dos razones. La
primera es que no necesita aprendizaje: las reglas son deterministas,
explicables y no tienen falsos positivos sobre dominios que el tenant ya conoce.
La segunda es que incluye la **suplantacion del nombre visible**, que la
Seccion 2.1.3 identifica como el unico vector que ni SPF, ni DKIM, ni DMARC
alcanzan: un correo enviado desde una cuenta de Gmail real, con toda la
autenticacion en verde, cuyo unico engano es que dice llamarse como el gerente.

Se distinguen seis formas de parecido, de la mas fuerte a la mas debil:

1. **Homoglifo**: el dominio usa caracteres de otro alfabeto que se ven igual
   (``аndina`` con "a" cirilica). Tras normalizar, coincide exactamente con uno
   legitimo. Es intencional por construccion: nadie registra eso por error.
2. **Distancia de edicion**: ``ariiba`` por ``arriba``, a una o dos ediciones.
3. **Sustitucion de sufijo**: ``arriba.com`` por ``arriba.com.ar``.
4. **Prefijo de marca**: ``arriba-insumos.com`` o ``bancodelplata-online.com``.
5. **Marca como token**: ``direccion-andina.com``.
6. **Nombre visible**: el nombre coincide con un contacto conocido, la direccion no.
"""

from __future__ import annotations

import time
from collections.abc import Iterable

from antiphishing.engine.contracts import AnalysisContext, LayerScore, Signal
from antiphishing.ingest.base import MULTI_LABEL_SUFFIXES, Address, NormalizedEmail
from antiphishing.textutil import damerau_levenshtein, normalize_name

LAYER = 3

# Caracteres de otros alfabetos que se ven como ASCII en un dominio. La lista es
# acotada a proposito: cubre los homoglifos que se usan en ataques reales sobre
# alfabeto latino sin arrastrar la tabla completa de confundibles de Unicode,
# que agregaria equivalencias que en la practica nadie explota.
_CONFUSABLES: dict[str, str] = {
    # Cirilico
    "а": "a",
    "е": "e",
    "о": "o",
    "р": "p",
    "с": "c",
    "х": "x",
    "у": "y",
    "і": "i",
    "ѕ": "s",
    "ԁ": "d",
    "һ": "h",
    "ј": "j",
    "қ": "q",
    "ш": "w",
    "м": "m",
    "н": "h",
    "г": "r",
    "б": "b",
    "т": "t",
    "к": "k",
    # Griego
    "α": "a",
    "ο": "o",
    "ε": "e",
    "ρ": "p",
    "ν": "v",
    "τ": "t",
    "ι": "i",
    "κ": "k",
    "μ": "m",
    "χ": "x",
    "γ": "y",
    "σ": "o",
    "η": "n",
    # Latino extendido y variantes tipograficas
    "ı": "i",
    "ɑ": "a",
    "ɡ": "g",
    "ᴏ": "o",
    "ᴀ": "a",
    "ǀ": "l",
    "ɩ": "i",
    "ɭ": "l",
    "ｅ": "e",
    "ａ": "a",
}

# Sustituciones mas agresivas: digitos por letras y digrafos por una letra.
# Se evaluan en una segunda pasada y con menos peso, porque tienen mas
# probabilidad de coincidir por casualidad con un dominio legitimo.
_AGGRESSIVE: dict[str, str] = {
    "0": "o",
    "1": "l",
    "3": "e",
    "4": "a",
    "5": "s",
    "7": "t",
    "8": "b",
    "9": "g",
}
_DIGRAPHS: tuple[tuple[str, str], ...] = (
    ("rn", "m"),
    ("vv", "w"),
    ("cl", "d"),
    ("ii", "u"),
    ("nn", "m"),
)

_SEPARATORS = "-_."
# Etiquetas mas cortas que esto no se comparan: 'sa', 'srl' o 'ar' coincidirian
# con demasiadas cosas.
_MIN_LABEL_LENGTH = 4

# Confianza cuando el dominio es desconocido y no se parece a ninguno conocido.
# Baja a proposito: en ese caso la capa no tiene informacion, no tiene buenas
# noticias. Ver la justificacion extensa en el metodo analyze.
_UNFAMILIAR_DOMAIN_CONFIDENCE = 0.3


def _decode_punycode(domain: str) -> str:
    """Convierte un dominio en punycode a su forma Unicode.

    Un homoglifo viaja por la red como ``xn--ndina-...``; hay que decodificarlo
    antes de poder ver que en realidad dice ``аndina``.
    """
    if "xn--" not in domain:
        return domain
    try:
        return domain.encode("ascii").decode("idna")
    except (UnicodeError, UnicodeDecodeError):
        return domain


def unicode_skeleton(text: str) -> str:
    """Normaliza homoglifos no ASCII a su equivalente latino."""
    return "".join(_CONFUSABLES.get(ch, ch) for ch in text.lower())


def aggressive_skeleton(text: str) -> str:
    """Normaliza tambien digitos y digrafos que imitan una sola letra."""
    folded = "".join(_AGGRESSIVE.get(ch, ch) for ch in unicode_skeleton(text))
    for digraph, replacement in _DIGRAPHS:
        folded = folded.replace(digraph, replacement)
    return folded


def _suffix_of(domain: str) -> str:
    """Sufijo publico del dominio: ``com.ar`` en ``arriba.com.ar``."""
    parts = domain.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in MULTI_LABEL_SUFFIXES:
        return ".".join(parts[-2:])
    return parts[-1] if parts else ""


def _label_of(domain: str) -> str:
    """Etiqueta registrable sin sufijo: ``arriba`` en ``arriba.com.ar``."""
    suffix = _suffix_of(domain)
    base = domain[: -(len(suffix) + 1)] if suffix and domain.endswith(suffix) else domain
    return base.split(".")[-1] if base else ""


def _tokens_of(label: str) -> list[str]:
    tokens = [label]
    for separator in _SEPARATORS:
        tokens = [part for token in tokens for part in token.split(separator)]
    return [t for t in tokens if t]


class HomographLayer:
    """Capa 3: parecido del dominio y del nombre visible con algo legitimo."""

    number = LAYER

    def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore:
        started = time.perf_counter()
        knowledge = ctx.knowledge

        sender_domain = email.sender.registrable_domain
        if not sender_domain:
            return LayerScore.unknown(
                LAYER,
                note="El remitente no tiene un dominio interpretable.",
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        own = knowledge.legitimate_domains()
        counterparts = knowledge.counterpart_domains()
        reference = own | counterparts

        signals: list[Signal] = []

        # Un dominio que el tenant reconoce no puede parecerse a si mismo. Este
        # corte temprano es lo que mantiene el falso positivo de la capa en cero
        # sobre el trafico habitual, que es la mayor parte del correo.
        if sender_domain in reference:
            signals.extend(_auth_signals(email, sender_domain, own, counterparts))
            signals.extend(self._display_name_signals(email, knowledge, is_known_domain=True))
            return LayerScore(
                layer=LAYER,
                score=_combine(signals),
                confidence=1.0,
                signals=tuple(signals),
                latency_ms=(time.perf_counter() - started) * 1000,
                note="El dominio remitente es uno de los dominios conocidos del tenant.",
            )

        decoded = _decode_punycode(sender_domain)
        auth = _auth_signals(email, sender_domain, own, counterparts)
        signals.extend(self._domain_signals(decoded, sender_domain, own, counterparts))
        signals.extend(self._display_name_signals(email, knowledge, is_known_domain=False))
        signals.extend(auth)

        # La confianza depende de tener contra que comparar. La falla de
        # autenticacion es la excepcion: no necesita referencia, la declara el
        # propio servidor receptor, asi que sostiene un juicio aun sin contexto.
        if not reference and auth:
            confidence = 0.8
            note = "Sin dominios de referencia: juzga solo la autenticacion del mensaje."
        elif not reference:
            confidence = 0.0
            note = "El tenant no tiene dominios de referencia cargados."
        elif signals:
            # Encontro un parecido concreto: afirma con seguridad.
            confidence = 1.0 if len(reference) >= 3 else 0.5
            note = ""
        else:
            # Dominio desconocido que no se parece a ninguno conocido. Aca la capa
            # NO esta diciendo "es seguro": esta diciendo que el asunto queda
            # fuera de su competencia, porque no imitar a nadie no es evidencia de
            # legitimidad -la mayoria de los remitentes nuevos tampoco imitan a
            # nadie-. Juzgar a un remitente desconocido es tarea de la capa 2.
            #
            # Declarar confianza plena aca era un error, y lo revelo el estudio de
            # ablacion: apagar esta capa MEJORABA el F1 de alerta, porque su cero
            # con peso 0,24 y confianza 1,0 diluia el puntaje de los ataques que
            # llegan desde dominios nuevos o desde una cuenta legitima
            # comprometida. Es el mismo principio de abstencion que ya aplicaban
            # las capas 1, 2 y 4; esta era la unica que lo violaba.
            confidence = _UNFAMILIAR_DOMAIN_CONFIDENCE
            note = (
                "El dominio remitente no figura entre los conocidos del tenant y "
                "tampoco se parece a ninguno: esta capa no tiene con que juzgarlo."
            )

        return LayerScore(
            layer=LAYER,
            score=_combine(signals),
            confidence=confidence,
            signals=tuple(signals),
            latency_ms=(time.perf_counter() - started) * 1000,
            note=note,
        )

    # -- dominio ---------------------------------------------------------- #

    def _domain_signals(
        self,
        decoded: str,
        raw_domain: str,
        own: Iterable[str],
        counterparts: Iterable[str],
    ) -> list[Signal]:
        own_set, counterpart_set = set(own), set(counterparts)
        reference = own_set | counterpart_set
        candidate_label = _label_of(decoded)
        candidate_suffix = _suffix_of(decoded)

        if not candidate_label:
            return []

        signals: list[Signal] = []
        skeleton = unicode_skeleton(candidate_label)
        aggressive = aggressive_skeleton(candidate_label)
        has_non_ascii = not decoded.isascii()

        # -- 1. homoglifo que colapsa exactamente en un dominio legitimo --- #
        for known in reference:
            known_label = _label_of(known)
            if len(known_label) < _MIN_LABEL_LENGTH:
                continue

            is_own = known in own_set
            if has_non_ascii and skeleton == known_label:
                signals.append(
                    Signal(
                        code="HOMOGRAPH_CONFUSABLE_EXACT",
                        weight=0.97,
                        evidence=(
                            f"El dominio del remitente usa caracteres de otro alfabeto "
                            f"que se ven identicos a los latinos: escrito con letras "
                            f"normales seria {known}, "
                            f"{'el dominio de la propia empresa' if is_own else 'un proveedor habitual'}."
                        ),
                        detail={
                            "dominio_recibido": raw_domain,
                            "dominio_imitado": known,
                            "normalizado": skeleton,
                            "es_dominio_propio": is_own,
                        },
                    )
                )
                continue

            # -- 2. distancia de edicion ---------------------------------- #
            distance = damerau_levenshtein(skeleton, known_label)
            if 0 < distance <= 2 and len(known_label) >= _MIN_LABEL_LENGTH:
                weight = 0.92 if distance == 1 else 0.74
                signals.append(
                    Signal(
                        code="HOMOGRAPH_EDIT_DISTANCE",
                        weight=weight,
                        evidence=(
                            f"El dominio {raw_domain} se parece a {known} pero no es el "
                            f"mismo: se diferencian en "
                            f"{distance} caracter{'es' if distance > 1 else ''}."
                        ),
                        detail={
                            "dominio_recibido": raw_domain,
                            "dominio_imitado": known,
                            "distancia": distance,
                            "es_dominio_propio": is_own,
                        },
                    )
                )
                continue

            # -- 3. mismo nombre, otro sufijo ----------------------------- #
            if skeleton == known_label and candidate_suffix != _suffix_of(known):
                signals.append(
                    Signal(
                        code="HOMOGRAPH_TLD_SWAP",
                        weight=0.86,
                        evidence=(
                            f"El nombre del dominio coincide con {known} pero la "
                            f"terminacion es distinta ({candidate_suffix} en lugar de "
                            f"{_suffix_of(known)})."
                        ),
                        detail={
                            "dominio_recibido": raw_domain,
                            "dominio_imitado": known,
                            "sufijo_recibido": candidate_suffix,
                            "sufijo_legitimo": _suffix_of(known),
                        },
                    )
                )
                continue

            # -- 4. prefijo de marca -------------------------------------- #
            if any(skeleton.startswith(known_label + sep) for sep in _SEPARATORS) or any(
                skeleton.endswith(sep + known_label) for sep in _SEPARATORS
            ):
                signals.append(
                    Signal(
                        code="HOMOGRAPH_BRAND_PREFIX",
                        weight=0.7,
                        evidence=(
                            f"El dominio agrega palabras al nombre de {known} para "
                            f"parecer suyo, pero es un dominio distinto."
                        ),
                        detail={
                            "dominio_recibido": raw_domain,
                            "dominio_imitado": known,
                        },
                    )
                )
                continue

            # -- 5. marca como token dentro del nombre -------------------- #
            if known_label in _tokens_of(aggressive):
                signals.append(
                    Signal(
                        code="HOMOGRAPH_BRAND_TOKEN",
                        weight=0.6,
                        evidence=(
                            f"El nombre del dominio incluye '{known_label}', que es el "
                            f"de {known}, pero el dominio no le pertenece."
                        ),
                        detail={
                            "dominio_recibido": raw_domain,
                            "dominio_imitado": known,
                            "token": known_label,
                        },
                    )
                )

        # -- caracteres no ASCII sin coincidencia identificada ------------- #
        if has_non_ascii and not any(s.code.startswith("HOMOGRAPH_CONFUSABLE") for s in signals):
            signals.append(
                Signal(
                    code="HOMOGRAPH_NON_ASCII_DOMAIN",
                    weight=0.62,
                    evidence=(
                        "El dominio del remitente contiene caracteres de otro alfabeto, "
                        "algo muy inusual en correo comercial legitimo."
                    ),
                    detail={"dominio_recibido": raw_domain, "decodificado": decoded},
                )
            )

        return _dedupe_strongest(signals)

    # -- nombre visible --------------------------------------------------- #

    def _display_name_signals(
        self,
        email: NormalizedEmail,
        knowledge,
        *,
        is_known_domain: bool,
    ) -> list[Signal]:
        """Detecta suplantacion del nombre visible.

        Es el vector que la autenticacion estandar no cubre: el correo puede
        venir de una cuenta de Gmail perfectamente legitima y aprobar SPF, DKIM y
        DMARC, porque el engano no esta en el sobre sino en la etiqueta.
        """
        display = email.sender.display_name
        if not display:
            return []

        normalized = normalize_name(display)
        if not normalized or len(normalized) < 5:
            return []

        known_names = knowledge.known_display_names()
        sender_email = email.sender.email
        sender_domain = email.sender.registrable_domain
        signals: list[Signal] = []

        def _mismo_titular(direcciones) -> bool:
            """True si el remitente es **otra direccion del mismo dominio**.

            Una organizacion usa varias casillas -``hello@``, ``updates@``,
            ``facturacion@``- y todas son legitimamente ella. Comparar solo la
            direccion exacta convertia eso en suplantacion del nombre visible:
            sobre correo real es un falso positivo garantizado, y se detecto asi
            (una alerta de riesgo 77 sobre un proveedor legitimo que empezo a
            escribir desde otra casilla de su propio dominio). El buzon sembrado
            no podia revelarlo porque cada contraparte tiene una sola direccion.

            La suplantacion que importa es la del nombre ajeno **desde otro
            dominio**, que es lo que sigue disparando.
            """
            if not sender_domain:
                return False
            return any(
                Address(email=conocida).registrable_domain == sender_domain
                for conocida in direcciones
            )

        # Coincidencia exacta del nombre con otra direccion.
        owners = known_names.get(normalized)
        if owners and sender_email not in owners and not _mismo_titular(owners):
            expected = sorted(owners)[0]
            signals.append(
                Signal(
                    code="DISPLAY_NAME_SPOOF",
                    weight=0.9 if not is_known_domain else 0.55,
                    evidence=(
                        f'El mensaje se presenta como "{display}", pero esa persona '
                        f"siempre escribe desde {expected}, no desde {sender_email}."
                    ),
                    detail={
                        "nombre_visible": display,
                        "direccion_recibida": sender_email,
                        "direcciones_conocidas": sorted(owners),
                    },
                )
            )
            return signals

        # Coincidencia parcial: el nombre conocido aparece dentro del visible,
        # como en "Martin Bilbao - Direccion".
        for known_name, addresses in known_names.items():
            if len(known_name) < 9 or " " not in known_name:
                continue
            if (
                known_name in normalized
                and sender_email not in addresses
                and not _mismo_titular(addresses)
            ):
                expected = sorted(addresses)[0]
                signals.append(
                    Signal(
                        code="DISPLAY_NAME_SPOOF_PARTIAL",
                        weight=0.72 if not is_known_domain else 0.4,
                        evidence=(
                            f'El nombre visible "{display}" incluye el de un contacto '
                            f"conocido, que en realidad escribe desde {expected}."
                        ),
                        detail={
                            "nombre_visible": display,
                            "nombre_conocido": known_name,
                            "direccion_recibida": sender_email,
                            "direcciones_conocidas": sorted(addresses),
                        },
                    )
                )
                break

        # El nombre visible invoca a una organizacion conocida y el dominio no
        # tiene nada que ver: "Banco del Plata - Seguridad" desde otro dominio.
        if not signals and not is_known_domain:
            reference = knowledge.legitimate_domains() | knowledge.counterpart_domains()
            sender_label = _label_of(email.sender.registrable_domain)
            collapsed = normalized.replace(" ", "")
            for known in reference:
                known_label = _label_of(known)
                if len(known_label) < 6 or known_label == sender_label:
                    continue
                if known_label in collapsed:
                    signals.append(
                        Signal(
                            code="DISPLAY_NAME_IMPERSONATES_ORG",
                            weight=0.68,
                            evidence=(
                                f'El remitente se presenta como "{display}", que '
                                f"remite a {known}, pero escribe desde "
                                f"{email.sender.registrable_domain}."
                            ),
                            detail={
                                "nombre_visible": display,
                                "organizacion_invocada": known,
                                "dominio_real": email.sender.registrable_domain,
                            },
                        )
                    )
                    break

        return signals


_AUTH_FAIL = frozenset({"fail", "softfail", "permerror"})


def _auth_signals(
    email: NormalizedEmail,
    sender_domain: str,
    own: Iterable[str],
    counterparts: Iterable[str],
) -> list[Signal]:
    """Senales de SPF, DKIM y DMARC (RF-06).

    El marco teorico (Seccion 2.1.3) sostiene dos cosas a la vez, y esta funcion
    respeta ambas. La primera: que la autenticacion **apruebe** no prueba nada,
    porque el BEC por nombre visible o por cuenta comprometida pasa los tres
    controles; por eso aca no hay ninguna senal que reste riesgo cuando todo da
    ``pass``. La segunda: que **falle** si es evidencia, y es mas fuerte cuanto
    mas conocido es el dominio que dice enviar. Un correo que dice venir del
    dominio propio de la empresa y no supera DMARC es la falsificacion mas
    directa posible; uno que dice venir de un proveedor declarado y falla es
    casi tan grave; uno de un dominio desconocido que falla solo suma.

    ``none`` (sin registro publicado o sin encabezado) no es falla: muchas PyMEs
    no publican DMARC, y castigarlo llenaria la bandeja de falsos positivos.
    """
    auth = email.auth
    dmarc_fail = auth.dmarc in _AUTH_FAIL
    spf_fail = auth.spf in _AUTH_FAIL
    dkim_ok = auth.dkim == "pass"
    if not dmarc_fail and not (spf_fail and not dkim_ok):
        return []

    detail = {"spf": auth.spf, "dkim": auth.dkim, "dmarc": auth.dmarc, "dominio": sender_domain}
    resumen = f"SPF={auth.spf}, DKIM={auth.dkim}, DMARC={auth.dmarc}"
    if sender_domain in set(own):
        return [
            Signal(
                code="AUTH_OWN_DOMAIN_SPOOF",
                weight=0.92,
                evidence=(
                    f"El mensaje dice venir del dominio propio de la empresa ({sender_domain}) "
                    f"pero no supera la autenticacion ({resumen}): alguien esta usando el "
                    "dominio de la empresa sin estar autorizado."
                ),
                detail=detail,
            )
        ]
    if sender_domain in set(counterparts):
        return [
            Signal(
                code="AUTH_COUNTERPART_FAIL",
                weight=0.75,
                evidence=(
                    f"El mensaje dice venir de {sender_domain}, una contraparte conocida, "
                    f"pero no supera la autenticacion ({resumen}): el remitente puede "
                    "estar falsificado."
                ),
                detail=detail,
            )
        ]
    return [
        Signal(
            code="AUTH_DMARC_FAIL" if dmarc_fail else "AUTH_SPF_FAIL",
            weight=0.45 if dmarc_fail else 0.3,
            evidence=(
                f"El servidor que recibio el correo no pudo verificar que provenga de "
                f"{sender_domain} ({resumen})."
            ),
            detail=detail,
        )
    ]


def _dedupe_strongest(signals: list[Signal]) -> list[Signal]:
    """Conserva, por tipo de senal, unicamente la de mayor peso.

    Un dominio se parece a varios legitimos a la vez con frecuencia; repetir la
    misma senal una vez por cada uno inflaria el puntaje y volveria ilegible la
    explicacion.
    """
    strongest: dict[str, Signal] = {}
    for signal in signals:
        current = strongest.get(signal.code)
        if current is None or signal.weight > current.weight:
            strongest[signal.code] = signal
    return sorted(strongest.values(), key=lambda s: s.weight, reverse=True)


def _combine(signals: list[Signal]) -> float:
    if not signals:
        return 0.0
    product = 1.0
    for signal in signals:
        product *= 1.0 - signal.weight
    return 1.0 - product
