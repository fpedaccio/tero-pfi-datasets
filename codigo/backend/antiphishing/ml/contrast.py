"""Contraste con un modelo de lenguaje de Google.

La Seccion 3.2 del informe describe este paso asi: cuando la confianza del modelo
propio es baja, el texto ya anonimizado se somete a un modelo de lenguaje de
Google como segunda opinion.

Dos propiedades importan mas que la exactitud del resultado:

**Solo viaja texto anonimizado.** Esta clase recibe el texto que produjo
``preprocess.pii`` y no tiene forma de acceder al original: no recibe el correo,
ni la sesion, ni la boveda del tenant. La garantia se sostiene por la firma del
metodo, no por disciplina de quien lo llama.

**Es opcional y no bloqueante.** Sin ``AP_GEMINI_API_KEY``, o sin red, la capa 5
sigue funcionando con su propio modelo. Cualquier fallo se reporta y se descarta:
una demo no puede depender de una llamada de red.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

import requests

from antiphishing.config import Settings

logger = logging.getLogger(__name__)

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_TIMEOUT_SECONDS = 12

_PROMPT = """Sos un analista de seguridad informatica. Vas a evaluar el texto de un correo
electronico corporativo en espanol para decidir si es un intento de fraude
(phishing o Business Email Compromise) o un mensaje legitimo.

El texto ya fue anonimizado: los datos personales y sensibles se reemplazaron por
marcadores como [EMAIL_1], [CBU_1], [CUIT_1], [NOMBRE_1] o [MONTO_1]. Tratalos
como si el dato estuviera presente; su presencia es informacion relevante.

Responde UNICAMENTE con un objeto JSON, sin texto alrededor y sin bloques de
codigo, con esta forma exacta:
{{"phishing": <0.0 a 1.0>, "confianza": <0.0 a 1.0>, "motivo": "<una oracion en espanol>"}}

Texto del correo:
---
{text}
---"""

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class ContrastUnavailable(RuntimeError):
    """El contraste remoto no pudo consultarse.

    Existe como excepcion propia para poder informar el fallo sin arrastrar el
    objeto de la peticion, cuya representacion incluye la URL y el cuerpo -es
    decir, la clave de la API y el texto del correo-.
    """


@dataclass(frozen=True, slots=True)
class ContrastVerdict:
    phishing_prob: float
    confidence: float
    rationale: str


class GeminiContrast:
    """Segunda opinion sobre texto anonimizado."""

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_api_key:
            raise ValueError("falta AP_GEMINI_API_KEY para habilitar el contraste")
        self._api_key = settings.gemini_api_key
        self._model = settings.gemini_model

    def classify(self, anonymized_text: str) -> ContrastVerdict | None:
        """Clasifica texto **ya anonimizado**. Devuelve None si no se pudo."""
        if not anonymized_text.strip():
            return None

        # Recorte defensivo: no hay razon para enviar cuerpos enormes y el costo
        # y la latencia crecen con el tamano.
        text = anonymized_text[:6000]

        payload = {
            "contents": [{"parts": [{"text": _PROMPT.format(text=text)}]}],
            "generationConfig": {
                "temperature": 0.0,
                "maxOutputTokens": 200,
                "responseMimeType": "application/json",
            },
        }
        # Los modelos 2.5 "piensan" antes de responder y esos tokens cuentan contra
        # maxOutputTokens: con 200 la respuesta se cortaba antes del JSON. Para
        # clasificar no hace falta el razonamiento, asi que se apaga.
        if "2.5-flash" in self._model:
            payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}

        # La clave va en un encabezado y no en la query string.
        #
        # Con la clave como parametro de consulta, los mensajes de excepcion de
        # requests incluyen la URL completa -clave incluida-, y quien los registre
        # la imprime en el log. En una demo sin red, el primer mensaje sospechoso
        # habria escrito la clave de la API en pantalla.
        try:
            response = requests.post(
                _ENDPOINT.format(model=self._model),
                headers={"x-goog-api-key": self._api_key},
                json=payload,
                timeout=_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            # Se reporta el tipo de error y el codigo, nunca el objeto completo:
            # su representacion arrastra la URL y el cuerpo de la peticion, que
            # contiene el texto del correo.
            respuesta = getattr(exc, "response", None)
            estado = getattr(respuesta, "status_code", None)
            # El mensaje de error de Google explica el 4xx (modelo inexistente,
            # campo invalido, clave rechazada) y no incluye ni la clave ni el texto.
            detalle = ""
            try:
                detalle = str(respuesta.json()["error"]["message"])[:200]
            except Exception:  # noqa: BLE001
                pass
            raise ContrastUnavailable(
                f"el contraste remoto no respondio ({type(exc).__name__}"
                f"{f', HTTP {estado}' if estado else ''}{f': {detalle}' if detalle else ''})"
            ) from None

        return self._parse(response.json())

    @staticmethod
    def _parse(body: dict) -> ContrastVerdict | None:
        try:
            raw = body["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            logger.warning("respuesta de Gemini sin contenido interpretable")
            return None

        match = _JSON_RE.search(raw)
        if match is None:
            logger.warning("respuesta de Gemini sin JSON: %r", raw[:120])
            return None

        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError:
            logger.warning("JSON invalido de Gemini: %r", match.group(0)[:120])
            return None

        try:
            phishing = float(parsed.get("phishing", 0.0))
            confidence = float(parsed.get("confianza", 0.0))
        except (TypeError, ValueError):
            return None

        return ContrastVerdict(
            phishing_prob=max(0.0, min(1.0, phishing)),
            confidence=max(0.0, min(1.0, confidence)),
            rationale=str(parsed.get("motivo", ""))[:300],
        )
