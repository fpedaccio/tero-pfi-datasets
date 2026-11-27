"""Conectores de ingesta de correo.

Toda fuente de correo (Gmail real, buzon sintetico, archivos .eml, texto pegado
en la UI) implementa el mismo protocolo ``EmailSource`` y entrega
``NormalizedEmail``. El motor multicapa no sabe de donde vino el correo: eso es
lo que permite que la demo corra sobre datos sembrados y el conector Gmail sea
un adaptador intercambiable.
"""

from antiphishing.ingest.base import (
    Address,
    Attachment,
    AuthResults,
    EmailSource,
    NormalizedEmail,
)

__all__ = [
    "Address",
    "Attachment",
    "AuthResults",
    "EmailSource",
    "NormalizedEmail",
]
