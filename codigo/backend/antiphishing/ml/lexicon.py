"""Lexico en espanol y taxonomia de intencion.

Cumple dos funciones distintas.

**Taxonomia de intencion.** El informe define en su alcance tres intenciones a
detectar: urgencia artificial, suplantacion de autoridad y solicitud de cambio de
datos bancarios o de pago. SpaPhish no trae esas tres etiquetas: trae el label
binario de phishing y las cinco dimensiones de persuasion de Ferreira. La
taxonomia del informe se **deriva**, entonces, de las dimensiones aprendidas mas
los patrones lexicos de este modulo. Es una derivacion documentada, no una
clasificacion aprendida, y conviene decirlo asi tambien en la defensa: si el
tribunal pregunta de donde salen esas tres clases, la respuesta es esta.

**Respaldo de ultimo recurso.** Si no hay checkpoint de BETO ni del baseline, la
capa 5 puntua con este lexico. Es el escalon mas debil de la cascada, pero
garantiza que la capa nunca quede muda.

Un detalle que vale la pena notar: este modulo opera sobre el texto **ya
anonimizado**, y eso lo hace mas facil, no mas dificil. Un CBU en claro habria
que reconocerlo con una expresion regular; el marcador ``[CBU_1]`` que dejo la
anonimizacion es una senal explicita e inequivoca de que el mensaje contiene
datos bancarios. Enmascarar preserva la senal y ademas la vuelve mas legible.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from antiphishing.textutil import strip_accents

# Intenciones del alcance del informe.
INTENT_URGENCY = "urgencia_artificial"
INTENT_AUTHORITY = "suplantacion_autoridad"
INTENT_BANKING = "cambio_datos_bancarios"
# Intenciones complementarias que aparecen en el corpus y ayudan a explicar.
INTENT_THREAT = "amenaza_consecuencia"
INTENT_CREDENTIALS = "pedido_credenciales"
INTENT_SECRECY = "pedido_secreto"

INTENT_LABELS: Mapping[str, str] = {
    INTENT_URGENCY: "Urgencia artificial",
    INTENT_AUTHORITY: "Suplantacion de autoridad",
    INTENT_BANKING: "Solicitud de cambio de datos bancarios o de pago",
    INTENT_THREAT: "Amenaza de consecuencia",
    INTENT_CREDENTIALS: "Pedido de credenciales",
    INTENT_SECRECY: "Pedido de reserva o secreto",
}

# Dimensiones de persuasion de Ferreira, Coventry y Lenzini (2015), tal como las
# anota SpaPhish. Se usan los mismos nombres que el dataset para que las
# etiquetas del modelo y las del lexico sean intercambiables.
PERSUASION_AUTHORITY = "authority"
PERSUASION_SOCIAL_PROOF = "social_proof"
PERSUASION_LIKING = "liking_similarity_deception"
PERSUASION_COMMITMENT = "commitment_integrity_reciprocation"
PERSUASION_DISTRACTION = "distraction"

PERSUASION_DIMENSIONS: tuple[str, ...] = (
    PERSUASION_AUTHORITY,
    PERSUASION_SOCIAL_PROOF,
    PERSUASION_LIKING,
    PERSUASION_COMMITMENT,
    PERSUASION_DISTRACTION,
)

PERSUASION_LABELS: Mapping[str, str] = {
    PERSUASION_AUTHORITY: "Autoridad",
    PERSUASION_SOCIAL_PROOF: "Prueba social",
    PERSUASION_LIKING: "Simpatia y engano",
    PERSUASION_COMMITMENT: "Compromiso y reciprocidad",
    PERSUASION_DISTRACTION: "Distraccion",
}


def _compile(patterns: Iterable[str]) -> tuple[re.Pattern[str], ...]:
    """Compila patrones asumiendo texto normalizado sin acentos y en minusculas."""
    return tuple(re.compile(p, re.IGNORECASE) for p in patterns)


# --------------------------------------------------------------------------- #
# Patrones por intencion
# --------------------------------------------------------------------------- #

_URGENCY = _compile(
    (
        r"\burgent(e|es|emente)\b",
        r"\bhoy mismo\b",
        r"\bahora mismo\b",
        r"\bde inmediato\b",
        r"\binmediatamente\b",
        r"\bcuanto antes\b",
        r"\bantes de las?\s+\d",
        r"\bantes del cierre\b",
        r"\bultimo aviso\b",
        r"\bult(imo|ima) (oportunidad|chance)\b",
        r"\ben (las )?proximas \d+ horas?\b",
        r"\ben \d+ horas?\b",
        r"\bdentro de las \d+ horas?\b",
        r"\bno puede esperar\b",
        r"\bno espera\b",
        r"\bvence hoy\b",
        r"\bexpira hoy\b",
        r"\bplazo (vence|perentorio)\b",
        r"\bpara (hoy|ya)\b",
        r"\bes para hoy\b",
    )
)

_AUTHORITY = _compile(
    (
        r"\b(soy|habla) (el|la) (gerente|director|presidente|socio|dueno)\b",
        r"\bdesde (la )?direccion\b",
        r"\bpor orden (del|de la)\b",
        r"\bte lo pido (yo|personalmente)\b",
        r"\bdirectamente conmigo\b",
        r"\bno lo pases por\b",
        r"\bno consultes con\b",
        r"\bautoriza(r|do|cion)? (el|este) pago\b",
        r"\bya lo (revise|aprobe|autorice)\b",
        r"\besta todo en orden\b",
        r"\bconfio en (vos|usted|ti)\b",
        r"\bme haces este favor\b",
        r"\b(gerencia|direccion) general\b",
        r"\bnecesito que (prepares|hagas|gestiones|compres)\b",
    )
)

# La intencion es "solicitud de cambio de datos bancarios o de pago", no
# "el mensaje menciona un pago". La distincion importa y costo un falso positivo:
# los patrones sueltos "transferencia", "orden de pago" y "titular" se activaban
# en correos legitimos como "adjuntamos el comprobante de la transferencia", que
# es justamente lo contrario de un pedido. Ahora se exige contexto de solicitud o
# de cambio.
_BANKING = _compile(
    (
        # Los marcadores que dejo la anonimizacion son la senal mas fuerte y la
        # mas facil de leer: el dato sensible no esta, pero su presencia si.
        r"\[CBU_\d+\]",
        r"\[ALIAS_\d+\]",
        r"\[IBAN_\d+\]",
        r"\[TARJETA_\d+\]",
        r"\bcbu\b",
        r"\bcvu\b",
        r"\balias\s*(?:cvu)?\s*(?:es|:|=)",
        r"\bnuev[ao]s? (cuenta|cbu|datos bancarios)\b",
        r"\bcbu (nuevo|actualizado|correcto)\b",
        r"\bcambi(o|amos|ar|en) de (cuenta|banco|entidad)\b",
        r"\bcambio de (datos bancarios|cuenta|cbu)\b",
        r"\bactualiz(ar|acion|en|a) (los |nuestros |sus )?datos (bancarios|de pago)\b",
        r"\bactualicen nuestros datos\b",
        r"\bcuenta (nueva|alternativa|distinta)\b",
        # "cuenta de facturacion nueva" no matcheaba la linea de arriba porque
        # el adjetivo queda despues del complemento.
        r"\bcuenta de (facturacion|cobros?|pagos?) (nueva|distinta|alternativa)\b",
        r"\bqueda sin efecto\b",
        # Solicitudes explicitas de mover dinero, no menciones de un pago hecho.
        r"\btransferir? (a|al|el|los)\b",
        r"\b(hacer|realizar|generar|procesar|emitir) (una |la |el )?"
        r"(transferencia|pago|orden de pago)\b",
        r"\b(prepar(a|es|ar)|gestion(a|es|ar)) (una |la |el )?"
        r"(transferencia|pago|orden de pago)\b",
        r"\babonen? a (esta|la siguiente|la nueva) cuenta\b",
        r"\bse (abonen?|pagu(e|en)) a (esta|la nueva)\b",
        r"\bdatos para (el|la) (pago|transferencia)\b",
        r"\btitular\s*:",
        r"\btarjetas? de regalo\b",
        r"\bgift ?cards?\b",
    )
)

_THREAT = _compile(
    (
        r"\bser[aá] (suspendid|bloquead|cancelad|dad[ao] de baja)",
        r"\bsuspension\b",
        r"\bembargo\b",
        r"\bgestion judicial\b",
        r"\bnotificacion judicial\b",
        r"\bcedula\b",
        r"\bintimacion\b",
        r"\bperder[aá] (el acceso|su cuenta)\b",
        r"\bmulta\b",
        r"\bsancion\b",
        r"\bdemanda\b",
        r"\bcausa (iniciada|judicial)\b",
        r"\bactividad (inusual|sospechosa)\b",
        r"\bcuenta (bloqueada|comprometida|suspendida)\b",
    )
)

_CREDENTIALS = _compile(
    (
        r"\bcontrasena\b",
        r"\bclave (fiscal|de acceso|personal)\b",
        r"\bvalid(ar|e|acion) (su|tu) (identidad|cuenta|condicion)\b",
        r"\bverific(ar|ue|acion) (su|tu) (cuenta|identidad)\b",
        r"\bingres(e|a) (aqui|ahora|al siguiente enlace)\b",
        r"\bhaga clic\b",
        r"\bactualice su contrasena\b",
        r"\brenovar? (su )?(clave|contrasena|acceso)\b",
        r"\bexpira (su|tu) (contrasena|clave)\b",
        r"\bdesbloquear? (su|tu) cuenta\b",
        # Pedidos en segunda persona y con articulo, que es como los escribe el
        # BEC conversacional. Los patrones de arriba salieron del corpus SpaPhish,
        # que es phishing transaccional y formal ("valide SU cuenta"); un correo
        # que dice "necesito que valides LA cuenta" o "vas a necesitar los datos
        # de la tarjeta" no matcheaba ninguno. Se detecto sobre un BEC real
        # dirigido a esta empresa, que quedo en limpio 15.
        r"\bdatos de (la|tu|su|mi) tarjeta\b",
        r"\bdatos de (la|tu|su) cuenta\b",
        r"\bvalid(ar|es|e|en|acion) (la|el|una|los|las) (cuenta|identidad|datos)\b",
        r"\bnecesit(o|amos) que (completes|complete|cargues|cargue|valides|valide)\b",
    )
)

_SECRECY = _compile(
    (
        r"\bno lo comentes\b",
        r"\bno se lo (digas|comentes)\b",
        r"\bconfidencial\b",
        r"\breserva (absoluta|total)\b",
        r"\bdiscrecion\b",
        r"\bentre nosotros\b",
        r"\bno quiero que se enteren\b",
        r"\bmanejalo (vos|directamente)\b",
        r"\btodavia no es publico\b",
        r"\bno lo pases por\b",
    )
)

_INTENT_PATTERNS: Mapping[str, tuple[re.Pattern[str], ...]] = {
    INTENT_URGENCY: _URGENCY,
    INTENT_AUTHORITY: _AUTHORITY,
    INTENT_BANKING: _BANKING,
    INTENT_THREAT: _THREAT,
    INTENT_CREDENTIALS: _CREDENTIALS,
    INTENT_SECRECY: _SECRECY,
}

# Cuantas coincidencias hacen falta para dar una intencion por saturada. Con dos
# expresiones distintas ya se considera plenamente presente.
_INTENT_SATURATION = 2

# Que dimensiones de persuasion implica cada intencion. Es el puente entre la
# taxonomia del informe y las etiquetas de SpaPhish, y lo que permite que el
# respaldo lexico emita las mismas dimensiones que el modelo entrenado.
_INTENT_TO_PERSUASION: Mapping[str, tuple[str, ...]] = {
    INTENT_URGENCY: (PERSUASION_DISTRACTION,),
    INTENT_AUTHORITY: (PERSUASION_AUTHORITY,),
    INTENT_BANKING: (PERSUASION_COMMITMENT,),
    INTENT_THREAT: (PERSUASION_AUTHORITY, PERSUASION_DISTRACTION),
    INTENT_CREDENTIALS: (PERSUASION_AUTHORITY,),
    INTENT_SECRECY: (PERSUASION_LIKING, PERSUASION_COMMITMENT),
}

# Peso de cada intencion en el puntaje lexico de phishing. El cambio de datos
# bancarios pesa mas que la urgencia porque la urgencia sola es cotidiana en el
# correo comercial legitimo.
_INTENT_RISK_WEIGHT: Mapping[str, float] = {
    INTENT_URGENCY: 0.30,
    INTENT_AUTHORITY: 0.45,
    INTENT_BANKING: 0.42,
    INTENT_THREAT: 0.52,
    INTENT_CREDENTIALS: 0.62,
    INTENT_SECRECY: 0.55,
}

_URL_RE = re.compile(r"https?://[^\s>)\]]+", re.IGNORECASE)
_IP_URL_RE = re.compile(r"https?://\d{1,3}(?:\.\d{1,3}){3}", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class IntentMatch:
    """Una intencion detectada, con las expresiones que la delataron."""

    intent: str
    score: float
    matches: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return INTENT_LABELS.get(self.intent, self.intent)


@dataclass(frozen=True, slots=True)
class LexiconResult:
    intents: tuple[IntentMatch, ...] = ()
    persuasion: Mapping[str, float] = field(default_factory=dict)
    phishing_score: float = 0.0
    urls: tuple[str, ...] = ()

    def intent(self, name: str) -> IntentMatch | None:
        return next((i for i in self.intents if i.intent == name), None)

    def has(self, name: str) -> bool:
        return any(i.intent == name for i in self.intents)


def _normalize(text: str) -> str:
    """Minusculas y sin acentos, preservando los marcadores de anonimizacion."""
    return strip_accents(text or "").lower()


def detect_intents(text: str) -> tuple[IntentMatch, ...]:
    """Detecta las intenciones presentes en el texto."""
    if not text:
        return ()
    normalized = _normalize(text)
    found: list[IntentMatch] = []

    for intent, patterns in _INTENT_PATTERNS.items():
        hits: list[str] = []
        for pattern in patterns:
            match = pattern.search(normalized)
            if match:
                hits.append(match.group(0).strip())
        if hits:
            score = min(1.0, len(hits) / _INTENT_SATURATION)
            found.append(
                IntentMatch(intent=intent, score=score, matches=tuple(dict.fromkeys(hits))[:4])
            )

    return tuple(sorted(found, key=lambda i: i.score, reverse=True))


def estimate_persuasion(intents: Sequence[IntentMatch]) -> dict[str, float]:
    """Estima las dimensiones de persuasion a partir de las intenciones.

    Solo se usa cuando no hay modelo entrenado: con checkpoint, las dimensiones
    las predice el modelo, que las aprendio de las anotaciones de tres expertos.
    """
    scores = dict.fromkeys(PERSUASION_DIMENSIONS, 0.0)
    for match in intents:
        for dimension in _INTENT_TO_PERSUASION.get(match.intent, ()):
            scores[dimension] = max(scores[dimension], match.score)
    return scores


def analyze_text(text: str) -> LexiconResult:
    """Analisis lexico completo: intenciones, persuasion y puntaje de riesgo."""
    intents = detect_intents(text)
    urls = tuple(dict.fromkeys(_URL_RE.findall(text or "")))[:8]

    # Union probabilistica ponderada de las intenciones presentes.
    product = 1.0
    for match in intents:
        weight = _INTENT_RISK_WEIGHT.get(match.intent, 0.3) * match.score
        product *= 1.0 - weight
    score = 1.0 - product

    # Un enlace a una direccion IP desnuda no tiene uso legitimo en correo
    # comercial.
    if _IP_URL_RE.search(text or ""):
        score = 1.0 - (1.0 - score) * (1.0 - 0.55)

    return LexiconResult(
        intents=intents,
        persuasion=estimate_persuasion(intents),
        phishing_score=min(1.0, score),
        urls=urls,
    )


# Unicas dos dimensiones de persuasion que se pueden invertir a una intencion.
#
# El mapa ``_INTENT_TO_PERSUASION`` es de muchos a muchos, asi que recorrerlo al
# revés inventa intenciones: "cambio de datos bancarios" implica la dimension de
# compromiso, y "pedido de secreto" tambien, de modo que invertir compromiso
# agregaba un pedido de secreto a todo mensaje que hablara de un CBU. Se invierten
# solo las dos dimensiones cuya correspondencia es practicamente biunivoca.
_PERSUASION_TO_INTENT: Mapping[str, str] = {
    PERSUASION_AUTHORITY: INTENT_AUTHORITY,
    PERSUASION_DISTRACTION: INTENT_URGENCY,
}


def derive_intents_from_persuasion(
    persuasion: Mapping[str, float],
    lexicon_intents: Sequence[IntentMatch],
    threshold: float = 0.5,
    *,
    from_model: bool = False,
) -> tuple[IntentMatch, ...]:
    """Combina las dimensiones predichas por el modelo con las senales lexicas.

    Es la derivacion explicita de la taxonomia del informe a partir de lo que el
    modelo si aprendio: cuando el modelo afirma una dimension con fuerza pero el
    lexico no encontro la intencion asociada, la intencion se agrega, porque el
    modelo reconoce formas de decirlo que el lexico no enumera.

    ``from_model`` es obligatorio y no decorativo. Con el respaldo lexico las
    dimensiones de persuasion **se derivaron de las intenciones**, asi que
    invertirlas seria razonar en circulo: se agregarian intenciones que nadie
    observo en el texto, atribuidas ademas a "el modelo semantico", que en ese
    caso no existe. Sin modelo entrenado, las intenciones del lexico se devuelven
    tal como estan.
    """
    if not from_model:
        return tuple(sorted(lexicon_intents, key=lambda i: i.score, reverse=True))

    by_intent = {match.intent: match for match in lexicon_intents}

    for dimension, intent in _PERSUASION_TO_INTENT.items():
        model_score = float(persuasion.get(dimension, 0.0))
        if model_score < threshold:
            continue
        existing = by_intent.get(intent)
        if existing is None:
            by_intent[intent] = IntentMatch(
                intent=intent,
                score=model_score,
                matches=("inferido por el modelo semantico",),
            )
        elif model_score > existing.score:
            by_intent[intent] = IntentMatch(
                intent=intent, score=model_score, matches=existing.matches
            )

    return tuple(sorted(by_intent.values(), key=lambda i: i.score, reverse=True))
