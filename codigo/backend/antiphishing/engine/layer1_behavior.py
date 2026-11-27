"""Capa 1 · Analisis conductual del remitente.

Mantiene, para cada remitente conocido del tenant, un perfil estadistico
-horarios y frecuencia de envio, cliente de correo, estructura de firmas- y
puntua cuanto se desvia el mensaje actual de ese perfil (Seccion 3.2 del
informe).

Es la capa que detecta la **cuenta legitima comprometida**: el caso en que el
remitente es real, el dominio es real y SPF, DKIM y DMARC dan pass, porque el
atacante entro con credenciales robadas. Ninguna senal de dominio ni de
autenticacion puede verlo; lo unico que cambia es el comportamiento.

La confianza es proporcional al historial disponible. Un remitente con dos
correos previos no tiene un perfil estadisticamente util, y la capa lo declara
bajando su confianza en lugar de emitir un juicio infundado.
"""

from __future__ import annotations

import time
from collections.abc import Sequence

from antiphishing.engine.contracts import (
    AnalysisContext,
    LayerScore,
    SenderProfile,
    Signal,
)
from antiphishing.ingest.base import NormalizedEmail
from antiphishing.textutil import (
    containment,
    extract_signature,
    normalize_name,
    word_shingles,
)

LAYER = 1

# Un correo repartido uniformemente en el dia caeria con esta probabilidad en
# una ventana de tres horas. Se usa como linea de base: un remitente que envia
# a esta hora al menos tanto como el azar no es anomalo.
_UNIFORM_WINDOW_SHARE = 3 / 24

# Similitud de firma por debajo de la cual se considera que la firma cambio.
_SIGNATURE_SIMILARITY_FLOOR = 0.25

# Horas de silencio a partir de las cuales se considera que una cuenta dormida
# se desperto, relativo a su intervalo habitual.
_DORMANT_GAP_FACTOR = 6.0


def _history_confidence(message_count: int) -> float:
    """Confianza de la capa segun el volumen de historial del remitente."""
    if message_count <= 0:
        return 0.0
    if message_count < SenderProfile.MIN_HISTORY:
        # Hay algo, pero no alcanza para hablar de un patron.
        return 0.15 + 0.05 * message_count
    return min(1.0, 0.45 + 0.55 * min(1.0, message_count / 30.0))


def _hour_window_share(histogram: Sequence[int], hour: int) -> tuple[float, int, int]:
    """Proporcion del historial del remitente en la ventana de +/-1 hora.

    Se usa una ventana y no la hora exacta porque nadie envia siempre al mismo
    minuto, y se recorre de forma circular para que las 23 y la 0 sean vecinas.
    """
    total = sum(histogram)
    if total <= 0:
        return 0.0, 0, 0
    window = sum(histogram[(hour + delta) % 24] for delta in (-1, 0, 1))
    return window / total, window, total


def _hour_anomaly(histogram: Sequence[int], hour: int) -> tuple[float, dict]:
    """Cuan inusual es esta hora para este remitente. 0 = habitual, 1 = nunca."""
    share, window, total = _hour_window_share(histogram, hour)
    if total <= 0:
        return 0.0, {}
    anomaly = 1.0 - min(1.0, share / _UNIFORM_WINDOW_SHARE)
    return anomaly, {
        "hora": hour,
        "correos_en_ventana": window,
        "historial_total": total,
        "proporcion": round(share, 4),
    }


class BehaviorLayer:
    """Capa 1: desvio del mensaje respecto del perfil historico del remitente."""

    number = LAYER

    def analyze(self, email: NormalizedEmail, ctx: AnalysisContext) -> LayerScore:
        started = time.perf_counter()
        profile = ctx.knowledge.sender_profile(email.sender.email)

        if profile is None:
            # Remitente desconocido: no es tarea de esta capa juzgarlo. Que sea
            # nuevo lo evalua la capa 2, que es la que mide la novedad del
            # vinculo. Aca solo se declara que no hay con que comparar.
            return LayerScore.unknown(
                LAYER,
                note="Sin historial previo de este remitente para este tenant.",
                latency_ms=(time.perf_counter() - started) * 1000,
            )

        signals: list[Signal] = []

        # -- horario inusual para este remitente -------------------------- #
        anomaly, detail = _hour_anomaly(profile.hour_histogram, email.sent_at.hour)
        if anomaly > 0.55:
            share_pct = detail.get("proporcion", 0.0) * 100
            signals.append(
                Signal(
                    code="SENDER_UNUSUAL_HOUR",
                    weight=anomaly,
                    evidence=(
                        f"Este remitente casi nunca escribe a esta hora: solo el "
                        f"{share_pct:.1f} % de sus {detail['historial_total']} correos "
                        f"anteriores llegaron alrededor de las "
                        f"{email.sent_at.hour:02d} h."
                    ),
                    detail=detail,
                )
            )

        # -- cambio de cliente de correo ---------------------------------- #
        current_mailer = email.header("X-Mailer") or email.header("User-Agent")
        if current_mailer and profile.mailers and current_mailer not in profile.mailers:
            signals.append(
                Signal(
                    code="SENDER_MAILER_CHANGED",
                    weight=0.62,
                    evidence=(
                        f"El mensaje se envio desde un programa de correo distinto "
                        f"del habitual de este remitente "
                        f"(habitual: {profile.dominant_mailer}; ahora: {current_mailer})."
                    ),
                    detail={
                        "habitual": profile.dominant_mailer,
                        "actual": current_mailer,
                        "conocidos": sorted(profile.mailers),
                    },
                )
            )

        # -- firma distinta ----------------------------------------------- #
        signature = extract_signature(email.body_text)
        if signature and profile.signature_shingles:
            # Contencion y no similitud de Jaccard: el perfil acumula todas las
            # firmas que el remitente uso alguna vez, y el mensaje actual trae
            # una sola. La pregunta es si esta firma se parece a alguna de las
            # conocidas, que es asimetrica. Con Jaccard, una firma corta contra un
            # perfil largo daba una similitud minuscula aunque coincidiera, y la
            # capa marcaba correo legitimo.
            similarity = containment(word_shingles(signature), profile.signature_shingles)
            if similarity < _SIGNATURE_SIMILARITY_FLOOR:
                signals.append(
                    Signal(
                        code="SENDER_SIGNATURE_MISMATCH",
                        weight=0.55 * (1.0 - similarity / _SIGNATURE_SIMILARITY_FLOOR),
                        evidence=(
                            "El cierre del mensaje no se parece a la firma que este "
                            "remitente usa habitualmente."
                        ),
                        detail={"similitud": round(similarity, 4)},
                    )
                )

        # -- Reply-To hacia un dominio nuevo ------------------------------ #
        if email.reply_to and email.reply_to.email:
            reply_domain = email.reply_to.registrable_domain
            sender_domain = email.sender.registrable_domain
            if (
                reply_domain
                and reply_domain != sender_domain
                and reply_domain not in profile.reply_to_domains
            ):
                signals.append(
                    Signal(
                        code="SENDER_REPLY_TO_NOVEL",
                        weight=0.78,
                        evidence=(
                            f"Si respondes, la respuesta no va al remitente sino a "
                            f"otro dominio ({reply_domain}), que este contacto nunca "
                            f"habia usado."
                        ),
                        detail={
                            "reply_to": email.reply_to.email,
                            "dominio_respuesta": reply_domain,
                            "dominio_remitente": sender_domain,
                            "conocidos": sorted(profile.reply_to_domains),
                        },
                    )
                )

        # -- nombre visible nuevo para esta direccion --------------------- #
        if email.sender.display_name and profile.display_names:
            known = {normalize_name(n) for n in profile.display_names}
            if normalize_name(email.sender.display_name) not in known:
                signals.append(
                    Signal(
                        code="SENDER_DISPLAY_NAME_NOVEL",
                        weight=0.4,
                        evidence=(
                            f"Esta direccion siempre se habia presentado con otro "
                            f"nombre visible (antes: "
                            f"{', '.join(sorted(profile.display_names)[:2])})."
                        ),
                        detail={
                            "actual": email.sender.display_name,
                            "conocidos": sorted(profile.display_names),
                        },
                    )
                )

        # -- cuenta dormida que se despierta ------------------------------ #
        if profile.mean_gap_hours > 0 and profile.is_established:
            silence_hours = (email.sent_at - profile.last_seen).total_seconds() / 3600.0
            threshold = profile.mean_gap_hours * _DORMANT_GAP_FACTOR
            if silence_hours > threshold:
                signals.append(
                    Signal(
                        code="SENDER_DORMANT_WAKE",
                        weight=min(0.6, 0.3 + silence_hours / (threshold * 4)),
                        evidence=(
                            f"Este remitente estuvo {silence_hours / 24:.0f} dias sin "
                            f"escribir, cuando lo habitual es cada "
                            f"{profile.mean_gap_hours / 24:.1f} dias."
                        ),
                        detail={
                            "horas_de_silencio": round(silence_hours, 1),
                            "intervalo_habitual_horas": round(profile.mean_gap_hours, 1),
                        },
                    )
                )

        score = _combine(signals)
        confidence = _history_confidence(profile.message_count)
        note = (
            ""
            if profile.is_established
            else (
                f"Perfil con solo {profile.message_count} correos previos: "
                f"la evidencia conductual es preliminar."
            )
        )

        return LayerScore(
            layer=LAYER,
            score=score,
            confidence=confidence,
            signals=tuple(signals),
            latency_ms=(time.perf_counter() - started) * 1000,
            note=note,
        )


def _combine(signals: list[Signal]) -> float:
    """Combina las senales de la capa en un puntaje.

    Se usa una union probabilistica (complemento del producto de los
    complementos) en lugar de una suma: dos senales moderadas deben elevar el
    puntaje sin que tres senales lo saturen artificialmente en 1.
    """
    if not signals:
        return 0.0
    product = 1.0
    for signal in signals:
        product *= 1.0 - signal.weight
    return 1.0 - product
