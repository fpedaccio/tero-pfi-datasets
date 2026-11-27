"""Contratos de ingesta: el correo normalizado y el protocolo de fuente.

``NormalizedEmail`` es la unica forma en que un correo entra al motor. Lleva
todo lo que las cinco capas necesitan medir, incluidos los resultados de
SPF/DKIM/DMARC: la Seccion 2.1.3 del informe argumenta que esos tres
mecanismos son necesarios pero insuficientes frente al BEC, y poder mostrar en
la demo un correo que los aprueba a los tres y sin embargo es fraudulento es
justamente la evidencia de esa afirmacion.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parseaddr
from typing import Protocol, runtime_checkable

# Proveedores de correo gratuito: el dominio **no** identifica a una organizacion.
#
# Importa para una decision concreta. La plataforma promueve a "dominio conocido
# del tenant" el dominio de cualquier remitente frecuente, y eso es correcto para
# `proveedor.com.ar`: si escribe seguido, la empresa lo conoce. Pero con
# `gmail.com` es falso y peligroso: que tres personas distintas escriban desde
# Gmail no dice nada sobre una cuarta. Cada direccion es un tercero distinto.
#
# Sin esta lista pasaba lo siguiente, medido sobre correo real: tres remitentes
# de Gmail frecuentes hacian que `gmail.com` entrara como dominio conocido, la
# capa 3 cortaba por lo sano -"el dominio remitente es conocido, no puede
# parecerse a si mismo"- y no analizaba nada, y la capa 2 degradaba su senal de
# primer contacto de 0.58 a 0.28. Un BEC enviado desde una cuenta de Gmail
# -que es de donde viene la mayoria- quedaba sin evaluar por dos capas de cinco.
PROVEEDORES_DE_CORREO_GRATUITO: frozenset[str] = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "hotmail.com",
        "hotmail.com.ar",
        "outlook.com",
        "outlook.com.ar",
        "live.com",
        "live.com.ar",
        "msn.com",
        "yahoo.com",
        "yahoo.com.ar",
        "icloud.com",
        "me.com",
        "aol.com",
        "protonmail.com",
        "proton.me",
        "gmx.com",
        "zoho.com",
        "fibertel.com.ar",
        "speedy.com.ar",
        "ciudad.com.ar",
    }
)


# Sufijos publicos de mas de una etiqueta relevantes para el mercado objetivo.
# Se mantiene una lista corta y explicita en lugar de depender de la Public
# Suffix List completa: la plataforma apunta a PyMEs argentinas y esta lista
# cubre sus dominios y los de sus contrapartes habituales sin agregar una
# dependencia que haya que actualizar por red.
MULTI_LABEL_SUFFIXES: frozenset[str] = frozenset(
    {
        "com.ar",
        "net.ar",
        "org.ar",
        "gob.ar",
        "gov.ar",
        "edu.ar",
        "int.ar",
        "mil.ar",
        "tur.ar",
        "coop.ar",
        "musica.ar",
        "seg.ar",
        "com.br",
        "com.mx",
        "com.uy",
        "com.py",
        "com.bo",
        "com.cl",
        "com.pe",
        "com.co",
        "com.ve",
        "com.ec",
        "co.uk",
        "org.uk",
        "gov.uk",
        "ac.uk",
        "com.es",
        "com.au",
        "co.jp",
        "com.cn",
    }
)

AUTH_VALUES = ("pass", "fail", "softfail", "neutral", "temperror", "permerror", "none")


@dataclass(frozen=True, slots=True)
class Address:
    """Direccion de correo con su nombre visible.

    La separacion entre ``display_name`` y ``email`` no es cosmetica: el
    *display name spoofing* (nombre visible de un contacto conocido sobre una
    direccion ajena) es el vector central del BEC y lo detecta la capa 3.
    """

    email: str
    display_name: str = ""

    @classmethod
    def parse(cls, raw: str) -> Address:
        """Construye una direccion desde la forma cruda de un header.

        Acepta ``Juan Perez <juan@x.com>``, ``<juan@x.com>`` y ``juan@x.com``.
        """
        display, addr = parseaddr(raw or "")
        return cls(email=(addr or "").strip().lower(), display_name=(display or "").strip())

    @property
    def domain(self) -> str:
        """Dominio completo, en minusculas. Cadena vacia si la direccion es invalida."""
        _, _, domain = self.email.rpartition("@")
        return domain

    @property
    def local(self) -> str:
        """Parte local (antes de la arroba)."""
        local, _, _ = self.email.partition("@")
        return local

    @property
    def registrable_domain(self) -> str:
        """Dominio registrable (eTLD+1), consciente de sufijos como ``com.ar``.

        ``facturas.proveedor.com.ar`` -> ``proveedor.com.ar``
        ``mail.google.com``           -> ``google.com``
        """
        domain = self.domain
        if not domain:
            return ""
        parts = domain.split(".")
        if len(parts) < 2:
            return domain
        last_two = ".".join(parts[-2:])
        if last_two in MULTI_LABEL_SUFFIXES and len(parts) >= 3:
            return ".".join(parts[-3:])
        return last_two

    @property
    def registrable_label(self) -> str:
        """Etiqueta registrable sin sufijo: ``proveedor.com.ar`` -> ``proveedor``.

        Es la unidad sobre la que la capa 3 mide distancia de edicion, para no
        contaminar la comparacion con el sufijo.
        """
        registrable = self.registrable_domain
        if not registrable:
            return ""
        parts = registrable.split(".")
        return parts[0] if parts else ""

    def __str__(self) -> str:
        return f"{self.display_name} <{self.email}>" if self.display_name else self.email


@dataclass(frozen=True, slots=True)
class AuthResults:
    """Resultado de las verificaciones estandar de autenticacion del correo."""

    spf: str = "none"
    dkim: str = "none"
    dmarc: str = "none"

    @property
    def all_pass(self) -> bool:
        return self.spf == "pass" and self.dkim == "pass" and self.dmarc == "pass"

    @property
    def any_fail(self) -> bool:
        return "fail" in (self.spf, self.dkim, self.dmarc)

    def as_dict(self) -> dict[str, str]:
        return {"spf": self.spf, "dkim": self.dkim, "dmarc": self.dmarc}


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    content_type: str = "application/octet-stream"
    size_bytes: int = 0
    sha256: str = ""

    @property
    def extension(self) -> str:
        _, _, ext = self.filename.rpartition(".")
        return ext.lower() if ext and ext != self.filename else ""


@dataclass(frozen=True, slots=True)
class NormalizedEmail:
    """Un correo listo para ser evaluado por el motor.

    ``sent_at`` sale del header ``Date`` (lo que declara el remitente) y
    ``received_at`` de la recepcion real. El desfasaje entre ambos es una senal
    de la capa 4, asi que los dos campos se conservan por separado.
    """

    message_id: str
    tenant_id: str
    mailbox: str
    sender: Address
    subject: str
    body_text: str
    sent_at: datetime
    received_at: datetime
    source: str = "synthetic"
    recipients: tuple[Address, ...] = ()
    cc: tuple[Address, ...] = ()
    reply_to: Address | None = None
    thread_id: str | None = None
    in_reply_to: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict)
    attachments: tuple[Attachment, ...] = ()
    auth: AuthResults = field(default_factory=AuthResults)
    # Correo que la propia casilla envio, no que recibio. Lo determina la fuente
    # con informacion autoritativa del proveedor (la etiqueta SENT de Gmail), no
    # mirando el remitente: un correo que **dice** venir de una direccion interna
    # es justamente el vector del BEC, y hay que seguir puntuandolo. El saliente
    # real alimenta el grafo -sirve para saber a quien le escribe la empresa y si
    # la relacion es reciproca- pero no se evalua como amenaza entrante.
    is_outbound: bool = False
    # Ground truth: presente solo en los datos sembrados y en la evaluacion.
    ground_truth: str | None = None
    scenario: str | None = None
    expected_layers: tuple[int, ...] = ()

    @property
    def is_automated(self) -> bool:
        """Correo generado por un sistema, no escrito por una persona.

        Son los rebotes ("no se pudo entregar"), las respuestas automaticas y
        los avisos de estado de entrega. **No son ni correo legitimo ni
        phishing**: son infraestructura, y el motor no tenia una categoria para
        ellos. Sobre correo real eso se noto enseguida -1.148 de 1.739 mensajes
        de un buzon eran rebotes, y el motor marco los 1.148 como alerta- porque
        la capa 2 los ve como primer contacto sin historial, la 4 los ve llegar
        a cualquier hora y la 5 encuentra en ellos el vocabulario que aprendio a
        asociar con fraude ("accion requerida", enlaces, urgencia).

        Se detectan por marcadores de protocolo y no por el nombre del
        remitente, que es lo que los hace confiables:

        - ``Return-Path: <>`` — el retorno nulo de RFC 5321, que existe
          precisamente para que un rebote no genere otro rebote.
        - ``Auto-Submitted:`` distinto de ``no`` — RFC 3834.
        - ``Content-Type: multipart/report; report-type=delivery-status`` — RFC 3464.

        Deliberadamente **no** se usa ``Precedence: bulk`` ni el prefijo
        ``no-reply@``: lo primero alcanza a los boletines comerciales legitimos y
        lo segundo es justamente lo que un atacante falsifica para imitar una
        notificacion. Excluirlos apagaria deteccion que hace falta.
        """
        cabeceras = {k.lower(): str(v).strip() for k, v in (self.headers or {}).items()}

        if "return-path" in cabeceras and cabeceras["return-path"] in ("<>", ""):
            return True
        auto = cabeceras.get("auto-submitted", "").lower()
        if auto and not auto.startswith("no"):
            return True
        return "report-type=delivery-status" in cabeceras.get("content-type", "").lower()

    @property
    def text_for_model(self) -> str:
        """Asunto + cuerpo, que es lo que consume la capa semantica."""
        return f"{self.subject}\n\n{self.body_text}".strip()

    @property
    def all_recipients(self) -> tuple[Address, ...]:
        return self.recipients + self.cc

    def header(self, name: str, default: str = "") -> str:
        """Lee un header sin importar como este capitalizado."""
        target = name.lower()
        for key, value in self.headers.items():
            if key.lower() == target:
                return value
        return default


@runtime_checkable
class EmailSource(Protocol):
    """Toda fuente de correo implementa esto y nada mas.

    Es el punto de intercambio que permite que la demo corra sobre el buzon
    sintetico determinista y que el conector Gmail real sea un adaptador
    enchufable sin tocar el motor.
    """

    name: str

    def fetch(
        self,
        tenant_id: str,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> Iterable[NormalizedEmail]:
        """Devuelve correos del tenant, del mas antiguo al mas reciente."""
        ...
