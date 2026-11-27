"""Capa 2 · Grafo de relaciones remitente/destinatario.

Puntua la novedad y la debilidad del vinculo entre el remitente y la casilla que
recibio el mensaje (Seccion 3.2 del informe). El grafo del tenant se construye
del historial: cada arista guarda cuantos correos hubo, desde cuando y si el
vinculo es reciproco.

Una aclaracion sobre el diseno. El informe pide atender "la primera aparicion de
una contraparte que solicita acciones sensibles", pero esa condicion es un
producto de dos capas: el vinculo lo mide esta, y el pedido sensible lo mide la
capa 5. Meter aqui la deteccion del pedido duplicaria la logica semantica y
volveria las capas dependientes entre si. La combinacion se resuelve en la
fusion, como boost de interaccion, y asi cada capa sigue midiendo una sola
dimension.

Por eso mismo, esta capa por si sola es deliberadamente moderada: un primer
contacto es normalisimo -toda relacion comercial empieza con uno- y marcarlo
como riesgoso generaria el diluvio de falsos positivos que la Seccion 2.1.4
critica en los metodos heuristicos. El primer contacto pesa cuando se combina
con algo mas.
"""

from __future__ import annotations

import time

from antiphishing.engine.contracts import AnalysisContext, LayerScore, Signal, feedback_of
from antiphishing.ingest.base import NormalizedEmail

LAYER = 2

# Senales que describen la novedad o la fragilidad del vinculo: son las que una
# confirmacion de legitimidad contesta (RF-11).
_NOVELTY_PREFIXES = (
    "GRAPH_FIRST_CONTACT",
    "GRAPH_WEAK_LINK",
    "GRAPH_NOT_RECIPROCAL",
    "GRAPH_NARROW_FANOUT",
    "GRAPH_ISOLATED_TARGET",
)

# Volumen de historial del tenant a partir del cual el grafo es informativo.
_MIN_TENANT_HISTORY = 120


def _graph_confidence(history_volume: int) -> float:
    """Sin grafo no hay juicio posible: la confianza crece con el historial."""
    if history_volume <= 0:
        return 0.0
    return min(1.0, 0.2 + 0.8 * min(1.0, history_volume / _MIN_TENANT_HISTORY))


class GraphLayer:
    """Capa 2: novedad y fragilidad del vinculo con el remitente."""

    number = LAYER

    def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore:
        started = time.perf_counter()
        knowledge = ctx.knowledge
        history_volume = knowledge.history_volume()
        confidence = _graph_confidence(history_volume)

        # La casilla importa: una confirmacion de legitimidad puede valer solo
        # dentro de la casilla que la escribio (ver Feedback.scope).
        feedback = feedback_of(knowledge, email.sender.email, email.mailbox)

        if confidence <= 0.0:
            # Sin grafo no hay juicio sobre el vinculo, pero un reporte previo
            # de la propia empresa no depende del historial: es un hecho.
            if feedback is not None and feedback.is_reported:
                return LayerScore(
                    layer=LAYER,
                    score=_reported_signal(feedback).weight,
                    confidence=0.8,
                    signals=(_reported_signal(feedback),),
                    latency_ms=(time.perf_counter() - started) * 1000,
                    note="Sin grafo todavia; pesa el reporte previo de la empresa.",
                )
            return LayerScore.unknown(
                LAYER,
                note="El tenant todavia no tiene grafo de relaciones.",
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        sender_domain = email.sender.registrable_domain
        own_domains = knowledge.legitimate_domains()
        is_internal = sender_domain in own_domains

        relationship = knowledge.relationship(email.sender.email, email.mailbox)
        signals: list[Signal] = []

        if relationship is None:
            # Primer contacto entre esta direccion y esta casilla.
            domain_is_new = sender_domain not in knowledge.known_sender_domains()

            if domain_is_new:
                signals.append(
                    Signal(
                        code="GRAPH_FIRST_CONTACT_NEW_DOMAIN",
                        weight=0.58,
                        evidence=(
                            f"Es el primer correo que la empresa recibe desde el "
                            f"dominio {sender_domain}."
                        ),
                        detail={"dominio": sender_domain, "casilla": email.mailbox},
                    )
                )
            else:
                signals.append(
                    Signal(
                        code="GRAPH_FIRST_CONTACT_KNOWN_DOMAIN",
                        weight=0.28,
                        evidence=(
                            f"Primer contacto de esta direccion con esta casilla, "
                            f"aunque el dominio {sender_domain} ya escribio antes a "
                            f"la empresa."
                        ),
                        detail={"dominio": sender_domain, "casilla": email.mailbox},
                    )
                )

            if is_internal:
                # Un remitente que dice ser de la empresa pero nunca le escribio
                # a esta casilla: o es alguien que recien entro, o no es de aca.
                signals.append(
                    Signal(
                        code="GRAPH_INTERNAL_WITHOUT_HISTORY",
                        weight=0.66,
                        evidence=(
                            "El remitente se presenta como interno de la empresa, "
                            "pero no hay registro de que haya escrito antes a esta "
                            "casilla."
                        ),
                        detail={"dominio": sender_domain},
                    )
                )
        else:
            if relationship.is_weak:
                signals.append(
                    Signal(
                        code="GRAPH_WEAK_LINK",
                        weight=0.34,
                        evidence=(
                            f"El vinculo con este remitente es debil: solo "
                            f"{relationship.message_count} correo(s) previo(s) a esta "
                            f"casilla."
                        ),
                        detail={
                            "correos_previos": relationship.message_count,
                            "desde": relationship.first_seen.date().isoformat(),
                        },
                    )
                )

            if not relationship.is_reciprocal:
                signals.append(
                    Signal(
                        code="GRAPH_NOT_RECIPROCAL",
                        weight=0.3,
                        evidence=(
                            "La relacion nunca fue de ida y vuelta: esta casilla "
                            "jamas le respondio a este remitente."
                        ),
                        detail={"correos_de_ida": relationship.message_count},
                    )
                )

            if relationship.shared_neighbors == 0 and not is_internal:
                # Un proveedor real habla con varias personas de la empresa; un
                # impostor concentra su atencion en una sola.
                signals.append(
                    Signal(
                        code="GRAPH_NARROW_FANOUT",
                        weight=0.36,
                        evidence=(
                            "Este remitente solo se comunica con esta casilla y con "
                            "ninguna otra de la empresa, algo inusual en un contacto "
                            "comercial genuino."
                        ),
                        detail={"casillas_alcanzadas": 1},
                    )
                )

        # El correo dirigido a una sola persona, sin copias, es la forma tipica
        # del fraude dirigido: aisla a la victima de cualquier verificacion.
        if not email.cc and len(email.recipients) <= 1 and relationship is None:
            signals.append(
                Signal(
                    code="GRAPH_ISOLATED_TARGET",
                    weight=0.22,
                    evidence=(
                        "El mensaje llega a una unica persona, sin nadie en copia, "
                        "de un remitente con el que no habia contacto previo."
                    ),
                    detail={"destinatarios": len(email.recipients), "en_copia": 0},
                )
            )

        # Lo que la empresa ya dijo de este remitente (RF-11). El feedback ensena
        # contexto, no arma listas blancas: confirmar a un remitente como
        # legitimo apaga solo las senales de NOVEDAD del vinculo, que es lo que
        # esa confirmacion contesta. Las demas capas lo siguen evaluando, porque
        # una cuenta legitima puede ser tomada por un tercero manana (capa 1).
        feedback_note = ""
        if feedback is not None and feedback.is_reported:
            signals.append(_reported_signal(feedback))
        elif feedback is not None and feedback.is_confirmed:
            signals = [s for s in signals if not s.code.startswith(_NOVELTY_PREFIXES)]
            feedback_note = (
                "Remitente confirmado como legitimo por la empresa: no se puntua la "
                "novedad del vinculo."
            )

        score = _combine(signals)
        note = feedback_note or (
            ""
            if history_volume >= _MIN_TENANT_HISTORY
            else f"Grafo con historial limitado ({history_volume} correos)."
        )

        return LayerScore(
            layer=LAYER,
            score=score,
            confidence=confidence,
            signals=tuple(signals),
            latency_ms=(time.perf_counter() - started) * 1000,
            note=note,
        )


def _reported_signal(feedback) -> Signal:
    return Signal(
        code="GRAPH_SENDER_REPORTED",
        weight=0.8,
        evidence=(
            "Personas de la empresa ya reportaron correos de este remitente como "
            f"fraudulentos ({feedback.reported} reporte(s))."
        ),
        detail={"reportes": feedback.reported, "confirmaciones": feedback.confirmed_legitimate},
    )


def _combine(signals: list[Signal]) -> float:
    if not signals:
        return 0.0
    product = 1.0
    for signal in signals:
        product *= 1.0 - signal.weight
    return 1.0 - product
