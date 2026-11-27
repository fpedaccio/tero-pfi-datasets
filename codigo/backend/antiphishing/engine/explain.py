"""Traduccion del veredicto a lenguaje claro y acciones seguras.

La Seccion 3.3 del informe pide que cada alerta "explique el motivo en lenguaje
claro" y ofrezca acciones seguras, para un usuario final de PyME que no es
especialista. Y la Seccion 2.1.2 fundamenta por que: la mediana entre abrir un
correo malicioso y entregar los datos es menor a un minuto, asi que la alerta
tiene que ser comprensible de un vistazo, no despues de leer un informe.

La explicacion se **compone de las senales que el motor efectivamente emitio**.
No hay un generador de texto paralelo que describa el veredicto por su cuenta: si
lo hubiera, podria divergir de lo que las capas midieron y la plataforma
explicaria algo distinto de lo que hizo. Cada oracion de la alerta es el campo
``evidence`` de una senal real.

Tres criterios de redaccion, tomados de las *personas* de la Seccion 3.5:

- Nada de jerga. Carla, la operadora de pagos, no tiene que saber que es un
  homoglifo Unicode; tiene que leer "el dominio se parece pero no es el mismo".
- Como maximo tres motivos. La alerta compite con la urgencia que el atacante
  fabrico, y una lista larga se saltea.
- Las acciones dependen del riesgo y de **que** se detecto: si el mensaje pide un
  cambio de CBU, la accion concreta es verificar por telefono al numero de
  siempre, no un consejo genérico.
"""

from __future__ import annotations

from antiphishing.config import RiskLevel
from antiphishing.engine.contracts import EngineVerdict, LayerScore, Signal

# Cuantos motivos se muestran en la alerta.
_MAX_REASONS = 3

_LEVEL_OPENING = {
    RiskLevel.CRITICAL: (
        "Este mensaje tiene indicios graves de ser un fraude. No respondas ni hagas lo que pide."
    ),
    RiskLevel.RISKY: (
        "Este mensaje es probablemente fraudulento. Verificalo antes de hacer "
        "cualquier cosa que pida."
    ),
    RiskLevel.SUSPICIOUS: (
        "Este mensaje tiene algo fuera de lo habitual. Vale la pena mirarlo con atencion."
    ),
    RiskLevel.CLEAN: "No se detectaron indicios de fraude en este mensaje.",
}

# Acciones especificas segun la senal dominante. Son mas utiles que un consejo
# general porque le dicen al usuario exactamente que hacer en este caso.
_ACTION_BY_SIGNAL: tuple[tuple[str, str], ...] = (
    (
        "SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS",
        "No cambies ningun dato bancario. Llama al proveedor al telefono que ya "
        "tenias registrado, nunca al que figura en este correo.",
    ),
    (
        "SEMANTIC_INTENT_PEDIDO_CREDENCIALES",
        "No ingreses tu contrasena en ningun enlace de este correo. Si tenes dudas, "
        "entra al sitio del proveedor escribiendo la direccion a mano.",
    ),
    (
        "DISPLAY_NAME_SPOOF",
        "Confirma con la persona por un canal aparte (telefono o mensaje directo) "
        "antes de hacer nada.",
    ),
    (
        "DISPLAY_NAME_SPOOF_PARTIAL",
        "Confirma con la persona por un canal aparte antes de hacer nada.",
    ),
    (
        "SENDER_REPLY_TO_NOVEL",
        "No uses el boton de responder: escribile a la direccion que ya tenias "
        "guardada de este contacto.",
    ),
    (
        "HOMOGRAPH_CONFUSABLE_EXACT",
        "Mira con atencion la direccion del remitente: no es el dominio real, aunque se lea igual.",
    ),
    (
        "AUTH_OWN_DOMAIN_SPOOF",
        "No respondas ni sigas instrucciones: el correo usa el dominio de la empresa "
        "sin autorizacion. Avisale al responsable de sistemas.",
    ),
    (
        "AUTH_COUNTERPART_FAIL",
        "Confirma con la contraparte por un canal aparte, usando el contacto que ya "
        "tenias guardado, antes de hacer nada.",
    ),
    (
        "SEMANTIC_INTENT_PEDIDO_SECRETO",
        "Que te pidan no comentarlo con nadie es en si mismo una senal de alarma: "
        "consultalo con tu responsable.",
    ),
)

_BASE_ACTIONS = {
    RiskLevel.CRITICAL: ("Reportar el mensaje", "No responder ni reenviar"),
    RiskLevel.RISKY: ("Verificar por otro canal", "Reportar el mensaje"),
    RiskLevel.SUSPICIOUS: ("Verificar por otro canal",),
    RiskLevel.CLEAN: (),
}


def _ranked_signals(verdict: EngineVerdict) -> list[Signal]:
    """Senales ordenadas por relevancia, no solo por peso.

    Se pondera el peso de la senal por la confianza de su capa: una senal fuerte
    de una capa que casi no sabe no debe encabezar la explicacion.
    """
    ranked: list[tuple[float, Signal]] = []
    for layer in verdict.layers:
        for signal in layer.signals:
            ranked.append((signal.weight * max(0.25, layer.confidence), signal))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [signal for _, signal in ranked]


def build_explanation(verdict: EngineVerdict) -> str:
    """Redacta la explicacion que ve el usuario final."""
    opening = _LEVEL_OPENING.get(verdict.level, _LEVEL_OPENING[RiskLevel.SUSPICIOUS])

    if verdict.level == RiskLevel.CLEAN:
        return opening

    reasons: list[str] = []

    # Los boosts van primero: describen la conjuncion que caracteriza al fraude,
    # que es mas informativa que cualquiera de sus partes por separado.
    for boost in verdict.boosts[:1]:
        reasons.append(boost.evidence)

    for signal in _ranked_signals(verdict):
        if len(reasons) >= _MAX_REASONS:
            break
        if signal.evidence and signal.evidence not in reasons:
            reasons.append(signal.evidence)

    if not reasons:
        return opening

    body = " ".join(f"{index}) {reason}" for index, reason in enumerate(reasons, start=1))
    return f"{opening} Motivos: {body}"


def build_actions(verdict: EngineVerdict) -> tuple[str, ...]:
    """Acciones seguras y concretas para este mensaje en particular."""
    if verdict.level == RiskLevel.CLEAN:
        return ()

    codes = {signal.code for signal in verdict.all_signals()}
    actions: list[str] = []

    for code, action in _ACTION_BY_SIGNAL:
        if code in codes and action not in actions:
            actions.append(action)

    for action in _BASE_ACTIONS.get(verdict.level, ()):
        if action not in actions:
            actions.append(action)

    return tuple(actions[:4])


def summarize_layer(score: LayerScore) -> str:
    """Resumen de una capa para el detalle del mensaje en la interfaz."""
    if score.confidence <= 0.0:
        return score.note or "Esta capa no pudo evaluar el mensaje."
    if not score.signals:
        return "Sin observaciones: esta dimension del mensaje se ve normal."
    top = score.top_signals(1)[0]
    return top.evidence


def explain(verdict: EngineVerdict) -> EngineVerdict:
    """Devuelve el veredicto con su explicacion y acciones ya redactadas."""
    from dataclasses import replace

    return replace(
        verdict,
        explanation=build_explanation(verdict),
        recommended_actions=build_actions(verdict),
    )
