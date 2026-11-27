"""Esquemas de entrada y salida de la API.

Una regla atraviesa este modulo: **la PII nunca sale en una respuesta salvo
cuando el consumidor es el propio tenant y la pide explicitamente**. Por eso el
listado de la bandeja y el detalle devuelven el cuerpo original -es el correo del
tenant, en su propio buzon- pero el endpoint de privacidad expone las dos
versiones lado a lado para que se vea exactamente que texto habria viajado a una
inferencia remota y que no.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class SignalOut(BaseModel):
    code: str
    weight: float
    evidence: str
    detail: dict = Field(default_factory=dict)


class LayerOut(BaseModel):
    layer: int
    name: str
    score: float
    confidence: float
    latency_ms: float
    note: str = ""
    signals: list[SignalOut] = Field(default_factory=list)


class BoostOut(BaseModel):
    code: str
    amount: float
    evidence: str
    layers: list[int] = Field(default_factory=list)


class VerdictOut(BaseModel):
    risk: float
    level: str
    explanation: str
    recommended_actions: list[str] = Field(default_factory=list)
    triggered_layers: list[int] = Field(default_factory=list)
    total_latency_ms: float = 0.0
    layers: list[LayerOut] = Field(default_factory=list)
    boosts: list[BoostOut] = Field(default_factory=list)
    semantic_backend: str = ""


class AuthOut(BaseModel):
    spf: str
    dkim: str
    dmarc: str
    all_pass: bool


class AttachmentOut(BaseModel):
    filename: str
    content_type: str
    size_bytes: int


class MessageSummary(BaseModel):
    """Fila de la bandeja.

    ``contenido`` declara que version del texto lleva esta fila segun la
    politica de visibilidad del tenant: 'original', 'anonimizado' u 'oculto'.
    La interfaz decide como renderizar sin tener que adivinarlo.
    """

    id: int
    message_id: str
    mailbox: str
    sender_email: str
    sender_display: str
    subject: str
    preview: str
    contenido: str = "original"
    received_at: datetime
    source: str
    has_attachments: bool
    risk: float | None = None
    level: str | None = None
    triggered_layers: list[int] = Field(default_factory=list)
    explanation: str = ""
    # Presentes solo en datos sembrados: permiten mostrar en la demo si el
    # motor acerto sobre cada caso.
    ground_truth: str | None = None
    scenario: str | None = None


class MessageDetail(MessageSummary):
    body_text: str
    reply_to: str = ""
    recipients: list[str] = Field(default_factory=list)
    cc: list[str] = Field(default_factory=list)
    thread_id: str | None = None
    headers: dict = Field(default_factory=dict)
    attachments: list[AttachmentOut] = Field(default_factory=list)
    auth: AuthOut
    pii_counts: dict = Field(default_factory=dict)
    expected_layers: list[int] = Field(default_factory=list)
    verdict: VerdictOut | None = None


class InboxPage(BaseModel):
    tenant_id: str
    total: int
    messages: list[MessageSummary] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    """Analisis en vivo de un correo pegado en la interfaz."""

    sender: str = Field(description="Remitente, admite 'Nombre <mail@dominio>'")
    subject: str = ""
    body: str = ""
    mailbox: str = Field(default="", description="Casilla del tenant que lo recibe")
    received_at: datetime | None = None
    # Lo pide la extension: antes de analizar, buscar el correo entre los que
    # ya ingirio el conector. El panel ("Analizar") no lo pide, porque ahi el
    # texto pegado es justamente uno que no esta en la bandeja.
    buscar_en_bandeja: bool = False


class AnalyzeResponse(BaseModel):
    verdict: VerdictOut
    anonymized_text: str
    pii_counts: dict = Field(default_factory=dict)
    # "bandeja" si el veredicto es el guardado del correo ingerido, "efimero"
    # si se calculo en el momento con lo que mando el cliente.
    origen: str = "efimero"
    # Id del correo en la bandeja, si se encontro. Es lo que permite responder
    # (reportar, confirmar, ignorar) desde la extension con el mismo endpoint
    # que el panel.
    message_id: int | None = None


class AnalyzeLoteItemIn(BaseModel):
    """Un correo de la lista, con lo poco que la fila del buzon expone."""

    # Identificador que elige el cliente para poder correlacionar la respuesta.
    id: str = Field(max_length=128)
    sender: str = ""
    subject: str = ""
    # En la vista de lista esto es el fragmento que muestra el proveedor, no el
    # cuerpo completo: alcanza para una lectura preliminar, no para la final.
    body: str = ""
    mailbox: str = ""


class AnalyzeLoteIn(BaseModel):
    """Analisis de varios correos en una sola peticion.

    Existe por la vista de lista de la extension: pedir uno por uno serian
    cincuenta peticiones por pantalla, cada una levantando el motor completo.
    """

    mensajes: list[AnalyzeLoteItemIn] = Field(max_length=60)


class AnalyzeLoteItemOut(BaseModel):
    """Veredicto abreviado: lo que hace falta para pintar una marca en la fila."""

    id: str
    risk: float
    level: str
    # Una linea, no la explicacion completa: la fila no tiene lugar para mas.
    consigna: str = ""
    triggered_layers: list[int] = Field(default_factory=list)
    # True cuando el analisis se hizo con el fragmento de la lista y no con el
    # cuerpo completo. La interfaz lo usa para no prometer mas de lo que sabe.
    preliminar: bool = True


class AnalyzeLoteOut(BaseModel):
    resultados: list[AnalyzeLoteItemOut] = Field(default_factory=list)


class PrivacyView(BaseModel):
    """Original y anonimizado lado a lado.

    Es la evidencia visual de la garantia de la Seccion 3.4: el texto de la
    derecha es el unico que puede abandonar el perimetro del tenant.
    """

    message_id: int
    original: str
    anonymized: str
    pii_counts: dict = Field(default_factory=dict)
    markers: list[str] = Field(default_factory=list)
    reconstructible: bool
    note: str = ""


class LevelCount(BaseModel):
    level: str
    count: int


class LayerActivity(BaseModel):
    layer: int
    name: str
    triggered: int
    mean_score: float


class MailboxRisk(BaseModel):
    mailbox: str
    display_name: str = ""
    total: int
    alerts: int
    max_risk: float


class DailyPoint(BaseModel):
    day: str
    total: int
    alerts: int


class DashboardOut(BaseModel):
    tenant_id: str
    tenant_name: str
    total_messages: int
    history_messages: int
    scored_messages: int
    alerts: int
    by_level: list[LevelCount] = Field(default_factory=list)
    layer_activity: list[LayerActivity] = Field(default_factory=list)
    top_mailboxes: list[MailboxRisk] = Field(default_factory=list)
    daily: list[DailyPoint] = Field(default_factory=list)
    top_scenarios: list[dict] = Field(default_factory=list)
    semantic_backend: str = ""
    mean_latency_ms: float = 0.0
    pii_markers_total: dict = Field(default_factory=dict)


class TenantOut(BaseModel):
    id: str
    name: str
    domains: list[str] = Field(default_factory=list)
    plan: str
    mailboxes: int
    business_hours: list[int] = Field(default_factory=list)


class ConnectorOut(BaseModel):
    provider: str
    status: str
    account: str = ""
    last_sync_at: datetime | None = None
    messages_ingested: int = 0
    last_error: str = ""
    writes_labels: bool = False


class ThresholdsIn(BaseModel):
    suspicious: float = Field(ge=0, le=100)
    risky: float = Field(ge=0, le=100)
    critical: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _crecientes(self) -> ThresholdsIn:
        """Los umbrales tienen que estar ordenados.

        ``SignalFusion.level_for`` evalua de mayor a menor y devuelve el primero
        que se cumple, asi que con umbrales desordenados -critico 10 y sospechoso
        90- todo mensaje con riesgo mayor a 10 sale "critico" y los otros dos
        niveles dejan de existir. La interfaz ya lo validaba, pero la API es la
        que tiene que garantizarlo: un cliente distinto del navegador propio no
        deberia poder dejar al tenant con una escala rota.
        """
        if not (self.suspicious < self.risky < self.critical):
            raise ValueError("Los umbrales deben ser crecientes: sospechoso < riesgoso < critico.")
        return self


class ThresholdsOut(BaseModel):
    suspicious: float
    risky: float
    critical: float
    weights: dict[str, float] = Field(default_factory=dict)
    rescored: int = 0


class FeedbackIn(BaseModel):
    # El actor no viene en el cuerpo: sale de la sesion. Un cliente que pudiera
    # declararse "administrador" en el JSON haria mentir al registro de auditoria.
    action: str = Field(description="reportar | ignorar | legitimo")
    comment: str = ""


class AbrirOriginalIn(BaseModel):
    """Apertura puntual del contenido original bajo politica restringida."""

    motivo: str = Field(default="", max_length=500)


class FeedbackOut(BaseModel):
    id: int
    action: str
    created_at: datetime


class MarcadoLegitimoOut(BaseModel):
    """Un remitente que alguien de la empresa marco como legitimo.

    Es lo que hay que poder mirar para poder dar de baja: sin esta lista, la
    baja existe en la API y no la puede usar nadie.

    El nombre es deliberado. El diseno llamaba a esto "confianza vigente", que
    es jerga: describe el efecto en el motor y no lo que la persona hizo. Lo
    que la persona hizo fue apretar "Es legitimo", y asi se llama.
    """

    id: int
    sender_email: str
    # usuario | empresa. Dice si vale solo en una casilla o en toda la empresa.
    scope: str
    # La casilla desde la que se confirmo. Importa sobre todo con alcance de
    # usuario, que es donde delimita el efecto.
    mailbox: str
    actor: str
    created_at: datetime
    expires_at: datetime | None = None


# --------------------------------------------------------------------------- #
# Organizacion: empresa, casillas, cuentas, contexto y alta guiada
# --------------------------------------------------------------------------- #

ROLES_DE_CUENTA = ("propietario", "administrador", "analista", "lector")
ESTADOS_DE_CUENTA = ("activo", "invitado", "suspendido")

# Jerarquia de los roles: un endpoint que exige "analista" acepta tambien a un
# administrador o propietario. El orden es el de ROLES_DE_CUENTA invertido.
JERARQUIA_DE_ROLES: dict[str, int] = {
    "lector": 0,
    "analista": 1,
    "administrador": 2,
    "propietario": 3,
}

# Cuanto contenido de los correos expone el panel. Ver TenantProfile.
NIVELES_DE_VISIBILIDAD = ("minimo", "intermedio", "completo")
TIPOS_DE_CONTRAPARTE = (
    "proveedor",
    "cliente",
    "banco",
    "organismo",
    "logistica",
    "servicio",
)
PERFILES_DE_SENSIBILIDAD = ("conservador", "equilibrado", "estricto", "personalizado")

# Traduccion del perfil de sensibilidad a los tres umbrales.
#
# Existe porque el destinatario de esta pantalla es Martin, el socio gerente de
# la Seccion 3.5, que "delega lo tecnico". Pedirle que elija un numero entre 0 y
# 100 para "sospechoso" es pedirle una decision que no tiene como tomar; pedirle
# que elija entre "prefiero que me avise de mas" y "prefiero que no me moleste"
# es una decision de negocio que si puede tomar. Los numeros de "equilibrado" son
# los calibrados que trae la configuracion.
UMBRALES_POR_PERFIL: dict[str, tuple[float, float, float]] = {
    "conservador": (45.0, 70.0, 88.0),
    "equilibrado": (35.0, 60.0, 80.0),
    "estricto": (25.0, 48.0, 70.0),
}


class TenantCreate(BaseModel):
    """Alta de una empresa. Es el primer paso del onboarding.

    Exige el correo del responsable y una contrasena: quien crea la empresa
    queda como propietario **con acceso real**. Sin eso, con autenticacion
    activa la empresa naceria inadministrable.
    """

    name: str = Field(min_length=2, max_length=200)
    domains: list[str] = Field(default_factory=list)
    plan: str = "pyme"
    business_hours_start: int = Field(default=8, ge=0, le=23)
    business_hours_end: int = Field(default=20, ge=1, le=24)
    cuit: str = ""
    industry: str = ""
    size_range: str = ""
    province: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    password: str = Field(min_length=10, max_length=200)

    @model_validator(mode="after")
    def _horario_valido(self) -> TenantCreate:
        if self.business_hours_start >= self.business_hours_end:
            raise ValueError("La hora de inicio debe ser menor que la de fin.")
        return self

    @model_validator(mode="after")
    def _responsable_con_correo(self) -> TenantCreate:
        limpio = self.contact_email.strip().lower()
        if not limpio or limpio.count("@") != 1 or "." not in limpio.split("@")[-1]:
            raise ValueError(
                "Hace falta el correo del responsable: es la cuenta propietaria "
                "con la que se administra la empresa."
            )
        return self


class TenantProfileIn(BaseModel):
    """Actualizacion parcial del perfil de la empresa.

    Todos los campos son opcionales y solo se aplican los que vinieron en el
    cuerpo: cada pantalla edita su seccion sin tener que reenviar el resto, que
    es lo que evita que guardar en "Notificaciones" pise lo que otra persona
    acaba de cambiar en "Datos de la empresa".
    """

    name: str | None = Field(default=None, min_length=2, max_length=200)
    domains: list[str] | None = None
    plan: str | None = None
    business_hours_start: int | None = Field(default=None, ge=0, le=23)
    business_hours_end: int | None = Field(default=None, ge=1, le=24)

    cuit: str | None = None
    industry: str | None = None
    size_range: str | None = None
    province: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None

    sensitivity: str | None = None
    notify_email: str | None = None
    notify_min_level: str | None = None
    weekly_digest: bool | None = None

    bank_changes_by_email: bool | None = None
    payment_verification_note: str | None = None

    data_owner_email: str | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    accept_terms: bool | None = None

    # Cuanto contenido ve el panel. Solo el propietario puede cambiarlo.
    content_visibility: str | None = None

    @field_validator("content_visibility")
    @classmethod
    def _visibilidad_valida(cls, value: str | None) -> str | None:
        if value is not None and value not in NIVELES_DE_VISIBILIDAD:
            raise ValueError(
                f"Nivel de visibilidad invalido. Validos: {', '.join(NIVELES_DE_VISIBILIDAD)}."
            )
        return value

    @field_validator("sensitivity")
    @classmethod
    def _sensibilidad_valida(cls, value: str | None) -> str | None:
        if value is not None and value not in PERFILES_DE_SENSIBILIDAD:
            raise ValueError(f"Perfil invalido. Validos: {', '.join(PERFILES_DE_SENSIBILIDAD)}.")
        return value

    @field_validator("notify_min_level")
    @classmethod
    def _nivel_valido(cls, value: str | None) -> str | None:
        validos = ("sospechoso", "riesgoso", "critico")
        if value is not None and value not in validos:
            raise ValueError(f"Nivel invalido. Validos: {', '.join(validos)}.")
        return value


class OnboardingCheck(BaseModel):
    """Un requisito del alta, con su estado real.

    El estado se **deriva de los datos**, no de un casillero marcado: el paso de
    casillas esta listo si hay casillas, no si alguien apreto "siguiente". Asi la
    lista no puede mentir sobre la configuracion de la empresa.
    """

    key: str
    label: str
    done: bool
    detail: str = ""
    optional: bool = False


class OnboardingOut(BaseModel):
    step: int
    total_steps: int
    completed: bool
    completed_at: datetime | None = None
    checklist: list[OnboardingCheck] = Field(default_factory=list)


class OnboardingIn(BaseModel):
    step: int | None = Field(default=None, ge=0)
    complete: bool | None = None


class TenantProfileOut(BaseModel):
    """Vista unificada de la empresa: lo del motor y lo de la operacion."""

    id: str
    name: str
    domains: list[str] = Field(default_factory=list)
    plan: str
    business_hours: list[int] = Field(default_factory=list)
    created_at: datetime | None = None

    cuit: str = ""
    industry: str = ""
    size_range: str = ""
    province: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""

    sensitivity: str = "equilibrado"
    notify_email: str = ""
    notify_min_level: str = "riesgoso"
    weekly_digest: bool = True

    bank_changes_by_email: bool = False
    payment_verification_note: str = ""

    data_owner_email: str = ""
    retention_days: int = 180
    accepted_terms_at: datetime | None = None
    content_visibility: str = "intermedio"

    thresholds: ThresholdsOut
    onboarding: OnboardingOut
    counts: dict[str, int] = Field(default_factory=dict)


class MailboxIn(BaseModel):
    """Alta o edicion de una casilla vigilada."""

    email: str = Field(min_length=3, max_length=320)
    display_name: str = ""
    role: str = "empleado"
    is_high_value: bool = False

    @field_validator("email")
    @classmethod
    def _parece_correo(cls, value: str) -> str:
        limpio = value.strip().lower()
        if limpio.count("@") != 1 or limpio.startswith("@") or limpio.endswith("@"):
            raise ValueError(f"'{value}' no es una direccion de correo valida.")
        if "." not in limpio.split("@", 1)[1]:
            raise ValueError(f"'{value}' no tiene un dominio valido.")
        return limpio


class MailboxOut(BaseModel):
    id: int
    email: str
    display_name: str = ""
    role: str = "empleado"
    is_high_value: bool = False
    # Metricas por casilla: hacen util la tabla de empleados sin ir al panel.
    messages: int = 0
    alerts: int = 0
    # ``True`` si el dominio de la casilla no figura entre los de la empresa.
    # No se rechaza -una PyME puede vigilar una casilla de otro dominio- pero se
    # avisa, porque casi siempre es un error de tipeo y degrada a la capa 3: los
    # dominios propios son la referencia contra la que mide los parecidos.
    domain_outside_tenant: bool = False


class MailboxImportIn(BaseModel):
    """Alta masiva desde texto pegado.

    Acepta una direccion por linea, con o sin nombre y rol:

        Carla Bianchi <pagos@andina.com.ar>, administracion
        compras@andina.com.ar

    Se eligio texto libre y no un archivo porque el caso real es copiar la lista
    de casillas desde la consola de Google Workspace o desde una planilla, y
    exigir un CSV con encabezados exactos agrega un paso que hace fracasar el
    alta justo donde no hay que perder al usuario.
    """

    text: str
    default_role: str = "empleado"


class MailboxImportOut(BaseModel):
    created: int = 0
    updated: int = 0
    rejected: list[str] = Field(default_factory=list)
    mailboxes: list[MailboxOut] = Field(default_factory=list)


class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str = ""
    role: str = "administrador"
    status: str = "activo"
    # Casilla vigilada de esta persona, si tiene una (habilita su vista de
    # empleado). None: cuenta sin casilla, como el tecnico del MSP.
    mailbox_id: int | None = None

    @field_validator("email")
    @classmethod
    def _parece_correo(cls, value: str) -> str:
        limpio = value.strip().lower()
        if limpio.count("@") != 1 or "." not in limpio.split("@")[-1]:
            raise ValueError(f"'{value}' no es una direccion de correo valida.")
        return limpio

    @field_validator("role")
    @classmethod
    def _rol_valido(cls, value: str) -> str:
        if value not in ROLES_DE_CUENTA:
            raise ValueError(f"Rol invalido. Validos: {', '.join(ROLES_DE_CUENTA)}.")
        return value

    @field_validator("status")
    @classmethod
    def _estado_valido(cls, value: str) -> str:
        if value not in ESTADOS_DE_CUENTA:
            raise ValueError(f"Estado invalido. Validos: {', '.join(ESTADOS_DE_CUENTA)}.")
        return value


class UserOut(BaseModel):
    """Cuenta del panel. Jamas incluye ``password_hash`` ni el token de invitacion."""

    id: int
    email: str
    full_name: str = ""
    role: str
    status: str
    invited_by: str = ""
    mailbox_id: int | None = None
    mailbox_email: str = ""
    # True si la cuenta ya activo su acceso (tiene contrasena).
    has_access: bool = False
    created_at: datetime
    last_access_at: datetime | None = None


# --------------------------------------------------------------------------- #
# Autenticacion y sesiones
# --------------------------------------------------------------------------- #


class TenantResumen(BaseModel):
    """Lo minimo que el panel necesita saber de la empresa de la sesion."""

    id: str
    name: str
    domains: list[str] = Field(default_factory=list)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)
    # El mismo correo puede existir en varias empresas (el tecnico del MSP).
    # Si la contrasena valida en mas de una, el login pide elegir con este campo.
    tenant_id: str | None = None


class LoginOut(BaseModel):
    """Resultado del login.

    O bien trae la sesion (``token`` + ``usuario`` + ``tenant``), o bien
    ``requiere_empresa=True`` con las empresas candidatas para reintentar
    eligiendo una. Nunca las dos cosas.
    """

    token: str | None = None
    usuario: UserOut | None = None
    tenant: TenantResumen | None = None
    requiere_empresa: bool = False
    empresas: list[TenantResumen] = Field(default_factory=list)


class SesionOut(BaseModel):
    usuario: UserOut
    tenant: TenantResumen
    rol: str
    visibilidad: str = "intermedio"
    casilla_vinculada: str | None = None
    # True cuando la sesion es la implicita del modo demo, sin login real.
    demo: bool = False


class CambioDeContrasenaIn(BaseModel):
    actual: str = Field(min_length=1, max_length=200)
    nueva: str = Field(min_length=10, max_length=200)


class TokenDeExtensionOut(BaseModel):
    """Token de larga vida para la extension de Chrome. Se muestra una sola vez."""

    token: str
    vence: datetime


# --------------------------------------------------------------------------- #
# Conectores de correo
# --------------------------------------------------------------------------- #


class ConnectorDeclareIn(BaseModel):
    """Casilla que se va a conectar. Va en el cuerpo y no en la query string:
    una direccion de correo es un dato personal y la URL queda en los logs de
    acceso y en el historial del navegador."""

    account: str = ""


class GmailAuthStartIn(BaseModel):
    account: str = ""
    # Pantalla a la que vuelve el navegador cuando Google responde.
    return_to: Literal["onboarding", "ajustes"] = "ajustes"


class GmailAuthStartOut(BaseModel):
    authorization_url: str
    expires_in: int = 600


class GmailSyncIn(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=2000)
    full: bool = False


class GmailSyncOut(BaseModel):
    provider: str = "gmail"
    status: str
    account: str = ""


class InvitacionOut(BaseModel):
    """Lo que ve quien abre un link de invitacion, antes de aceptarlo."""

    email: str
    full_name: str = ""
    empresa: str
    vence: datetime


class InvitacionCreadaOut(BaseModel):
    """Se devuelve una sola vez: el token no se puede reconstruir despues."""

    link: str
    vence: datetime


class AceptarInvitacionIn(BaseModel):
    password: str = Field(min_length=10, max_length=200)
    full_name: str = ""


class AltaDeEmpresaOut(BaseModel):
    """Alta de empresa: el perfil creado mas la sesion del propietario.

    El token es imprescindible: los pasos 2 a 6 del onboarding llaman endpoints
    que exigen sesion, y sin auto-login el alta quedaria trabada en el paso 1.
    """

    perfil: TenantProfileOut
    token: str
    usuario: UserOut


class CounterpartyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    domain: str = ""
    email: str = ""
    contact_name: str = ""
    kind: str = "proveedor"
    handles_payments: bool = False
    notes: str = ""

    @field_validator("kind")
    @classmethod
    def _tipo_valido(cls, value: str) -> str:
        if value not in TIPOS_DE_CONTRAPARTE:
            raise ValueError(f"Tipo invalido. Validos: {', '.join(TIPOS_DE_CONTRAPARTE)}.")
        return value

    @model_validator(mode="after")
    def _identificable(self) -> CounterpartyIn:
        """Sin dominio ni direccion, la contraparte no le sirve al motor.

        Es lo que la distingue de una agenda de contactos: lo que la capa 3
        consume es el dominio, asi que una contraparte sin dominio ni correo
        seria una fila decorativa que promete una proteccion que no da.
        """
        if not (self.domain.strip() or self.email.strip()):
            raise ValueError("Hay que indicar al menos el dominio o una direccion.")
        return self


class CounterpartyOut(BaseModel):
    id: int
    name: str
    domain: str = ""
    email: str = ""
    contact_name: str = ""
    kind: str
    handles_payments: bool = False
    notes: str = ""
    origin: str = "declarada"
    created_at: datetime
    # Correos observados de ese dominio: distingue lo declarado y confirmado por
    # el trafico real de lo declarado que todavia nunca escribio.
    observed_messages: int = 0


class CounterpartySuggestion(BaseModel):
    """Dominio que ya le escribe a la empresa y todavia no esta declarado.

    Convierte el paso mas tedioso del alta -escribir a mano diez proveedores- en
    confirmar una lista que la plataforma ya dedujo del historial.
    """

    name: str
    domain: str
    email: str = ""
    messages: int = 0
    mailboxes: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None


class CounterpartyImportIn(BaseModel):
    """Alta masiva de contrapartes desde texto pegado, una por linea."""

    text: str
    default_kind: str = "proveedor"


class DeleteTenantIn(BaseModel):
    """Confirmacion explicita para borrar una empresa.

    Se exige escribir el nombre porque la operacion borra los correos, los
    perfiles y el registro de auditoria del cliente y no hay papelera.
    """

    confirm_name: str
