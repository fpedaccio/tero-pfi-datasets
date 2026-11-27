"""Esquema de la base: toda tabla lleva ``tenant_id``.

Es la segunda garantia de la Seccion 3.4 del informe -el aislamiento logico
multi-tenant- en su forma concreta: cada registro (correo, perfil, relacion,
metrica) porta el identificador de su tenant y todo indice arranca por esa
columna. El cumplimiento en tiempo de ejecucion lo impone ``tenancy.py``, que
es la unica puerta de acceso; este modulo garantiza que la columna exista y
este indexada para que ese filtro sea barato.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    """Un cliente de la plataforma."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Dominios propios: insumo de la capa 3 para detectar parecidos.
    domains: Mapped[list] = mapped_column(JSON, default=list)
    plan: Mapped[str] = mapped_column(String(32), default="pyme")
    business_hours_start: Mapped[int] = mapped_column(Integer, default=8)
    business_hours_end: Mapped[int] = mapped_column(Integer, default=20)
    # Umbrales propios del tenant; si son nulos se usan los de config.
    threshold_suspicious: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_risky: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_critical: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    mailboxes: Mapped[list[Mailbox]] = relationship(back_populates="tenant")


class Mailbox(Base):
    """Casilla interna del tenant."""

    __tablename__ = "mailboxes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_mailbox_tenant_email"),
        Index("ix_mailbox_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(64), default="empleado")
    is_high_value: Mapped[bool] = mapped_column(Boolean, default=False)

    tenant: Mapped[Tenant] = relationship(back_populates="mailboxes")


class Message(Base):
    """Un correo ingerido.

    ``body_text`` guarda el cuerpo original y ``anonymized_text`` la version con
    marcadores. El original nunca sale del tenant; el anonimizado es el unico
    que puede viajar a una inferencia remota. ``pii_map`` es el mapa de
    reconstruccion, cifrado con la clave derivada del tenant.
    """

    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "message_id", name="uq_message_tenant_msgid"),
        Index("ix_message_tenant_received", "tenant_id", "received_at"),
        Index("ix_message_tenant_sender", "tenant_id", "sender_email"),
        Index("ix_message_tenant_mailbox", "tenant_id", "mailbox"),
        Index("ix_message_tenant_thread", "tenant_id", "thread_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str] = mapped_column(String(320), nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="synthetic")
    mailbox: Mapped[str] = mapped_column(String(320), nullable=False)

    sender_email: Mapped[str] = mapped_column(String(320), nullable=False)
    sender_display: Mapped[str] = mapped_column(String(200), default="")
    reply_to: Mapped[str] = mapped_column(String(320), default="")
    recipients: Mapped[list] = mapped_column(JSON, default=list)
    cc: Mapped[list] = mapped_column(JSON, default=list)

    subject: Mapped[str] = mapped_column(Text, default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    anonymized_text: Mapped[str] = mapped_column(Text, default="")
    pii_map: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    pii_counts: Mapped[dict] = mapped_column(JSON, default=dict)

    sent_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    thread_id: Mapped[str | None] = mapped_column(String(320), nullable=True)
    in_reply_to: Mapped[str | None] = mapped_column(String(320), nullable=True)

    headers: Mapped[dict] = mapped_column(JSON, default=dict)
    attachments: Mapped[list] = mapped_column(JSON, default=list)
    spf: Mapped[str] = mapped_column(String(16), default="none")
    dkim: Mapped[str] = mapped_column(String(16), default="none")
    dmarc: Mapped[str] = mapped_column(String(16), default="none")

    # Solo en datos sembrados y de evaluacion.
    ground_truth: Mapped[str | None] = mapped_column(String(32), nullable=True)
    scenario: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expected_layers: Mapped[list] = mapped_column(JSON, default=list)

    # ``is_history`` marca los correos que solo existen para construir perfiles
    # y grafo. No se muestran en la bandeja ni entran en las metricas.
    is_history: Mapped[bool] = mapped_column(Boolean, default=False)

    verdict: Mapped[Verdict | None] = relationship(
        back_populates="message", uselist=False, cascade="all, delete-orphan"
    )
    # La relacion casi no se navega, pero su presencia le dice a la unidad de
    # trabajo que un correo depende de su tenant. Sin ella el orden de insercion
    # entre tenants y correos no esta garantizado y la clave foranea falla en el
    # primer flush que los mezcle. No puede ser viewonly: las relaciones de solo
    # lectura quedan fuera del grafo de dependencias del flush.
    tenant: Mapped[Tenant] = relationship()


class Verdict(Base):
    """Resultado del motor sobre un correo, con la traza completa de capas."""

    __tablename__ = "verdicts"
    __table_args__ = (
        Index("ix_verdict_tenant_level", "tenant_id", "level"),
        Index("ix_verdict_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    message_pk: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, unique=True
    )

    risk: Mapped[float] = mapped_column(Float, nullable=False)
    level: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="")
    recommended_actions: Mapped[list] = mapped_column(JSON, default=list)
    # Traza por capa: el insumo directo de la explicacion y de la auditoria.
    layers: Mapped[list] = mapped_column(JSON, default=list)
    boosts: Mapped[list] = mapped_column(JSON, default=list)
    triggered_layers: Mapped[list] = mapped_column(JSON, default=list)
    total_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    engine_version: Mapped[str] = mapped_column(String(32), default="0.1.0")
    semantic_backend: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    message: Mapped[Message] = relationship(back_populates="verdict")


class SenderProfileRow(Base):
    """Perfil conductual historico de un remitente ante un tenant (capa 1)."""

    __tablename__ = "sender_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "sender_email", name="uq_profile_tenant_sender"),
        Index("ix_profile_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sender_email: Mapped[str] = mapped_column(String(320), nullable=False)

    message_count: Mapped[int] = mapped_column(Integer, default=0)
    first_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    hour_histogram: Mapped[list] = mapped_column(JSON, default=lambda: [0] * 24)
    mean_gap_hours: Mapped[float] = mapped_column(Float, default=0.0)
    mailers: Mapped[dict] = mapped_column(JSON, default=dict)
    signature_shingles: Mapped[list] = mapped_column(JSON, default=list)
    reply_to_domains: Mapped[list] = mapped_column(JSON, default=list)
    display_names: Mapped[list] = mapped_column(JSON, default=list)
    is_counterpart: Mapped[bool] = mapped_column(Boolean, default=False)


class RelationshipRow(Base):
    """Arista del grafo de comunicacion del tenant (capa 2)."""

    __tablename__ = "relationships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "sender_email", "recipient_email", name="uq_rel_tenant_pair"),
        Index("ix_rel_tenant_sender", "tenant_id", "sender_email"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sender_email: Mapped[str] = mapped_column(String(320), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(320), nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    first_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Feedback(Base):
    """Retroalimentacion del usuario final sobre una alerta.

    Reportar, ignorar o confirmar la legitimidad de un mensaje senalado. Es el
    insumo del reentrenamiento y, sobre todo, lo que la capa 2 consulta para
    saber que dijo la empresa de un remitente.

    **Acusar y absolver no son simetricos, y es a proposito.**

    Reportar un fraude tiene efecto inmediato y puede hacerlo cualquiera: el
    costo de equivocarse es que Tero mire con mas atencion un correo que estaba
    bien, y el de no poder reportar es que un fraude siga su curso.

    Confirmar como legitimo es lo contrario: **apaga** senales. Por eso lleva
    alcance, vencimiento y revocacion.

    - ``scope="usuario"`` -el valor por defecto- vale solo para los correos de
      la casilla desde la que se confirmo.
    - ``scope="empresa"`` vale para toda la empresa y lo decide quien tiene el
      rol para decidir por terceros: administrador o propietario.
    - ``expires_at`` vence a los 180 dias. Una relacion comercial es un hecho
      que envejece: el dominio de un proveedor que cerro lo puede recomprar
      cualquiera, y una lista blanca perpetua es deuda de seguridad que crece
      sola.
    - ``revoked_at`` existe porque antes no habia vuelta atras, que es tan
      grave como el alta sin control.

    Sin esto, un atacante que comprometia la casilla de menor privilegio se
    mandaba un correo a si mismo, apretaba "Es legitimo" y apagaba las senales
    de novedad de su propio dominio para toda la empresa, al instante y para
    siempre. Ahora esa confirmacion vale unicamente dentro de la casilla que ya
    tenia tomada, que no le da nada que no tuviera.
    """

    __tablename__ = "feedback"
    __table_args__ = (Index("ix_feedback_tenant", "tenant_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    message_pk: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)  # reportar|ignorar|legitimo
    actor: Mapped[str] = mapped_column(String(320), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    # usuario|empresa. Solo significa algo cuando action == "legitimo".
    scope: Mapped[str] = mapped_column(String(16), default="usuario", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def is_active(self) -> bool:
        """Si esta confirmacion todavia cuenta: ni revocada ni vencida."""
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None and self.expires_at <= datetime.now():
            return False
        return True


#: Cuanto dura una confirmacion de legitimidad antes de vencer.
DIAS_DE_CONFIANZA = 180


class AuditLog(Base):
    """Registro de auditoria del panel de administracion (Seccion 3.3)."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_tenant_at", "tenant_id", "at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(320), default="sistema")
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target: Mapped[str] = mapped_column(String(320), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class ConnectorState(Base):
    """Estado de un conector de correo por tenant."""

    __tablename__ = "connector_state"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", name="uq_connector_tenant_provider"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="desconectado")
    account: Mapped[str] = mapped_column(String(320), default="")
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    history_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Punto de corte de Microsoft Graph: el @odata.deltaLink (o el nextLink de
    # una ronda cortada por el limite) de la ultima sincronizacion. Es una URL
    # completa, mucho mas larga que un historyId de Gmail.
    delta_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    messages_ingested: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    # Token OAuth cifrado con la clave derivada del tenant.
    token_blob: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class OAuthState(Base):
    """Estado anti-CSRF de un flujo OAuth en curso.

    El callback de Google llega **sin** sesion: es una navegacion que viene de
    accounts.google.com, sin el Bearer del panel. La identidad tiene que salir
    de algun lado, y sale de aca: el ``state`` que viaja en la URL es un token
    opaco de un solo uso, y esta fila dice a que tenant pertenece, quien inicio
    el flujo y a que pantalla hay que volver.

    Se prefiere una fila a un ``state`` firmado con HMAC porque da semantica de
    un solo uso -que es la defensa contra el replay- sin inventar criptografia
    propia, y porque permite guardar el ``return_to`` y el actor para auditar.
    """

    __tablename__ = "oauth_states"
    __table_args__ = (
        UniqueConstraint("state", name="uq_oauth_state"),
        Index("ix_oauth_state_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), default="gmail")
    # Email de quien inicio el flujo, para la auditoria del conector.
    initiated_by: Mapped[str] = mapped_column(String(320), default="")
    # Pantalla a la que vuelve el navegador: onboarding | ajustes.
    return_to: Mapped[str] = mapped_column(String(32), default="ajustes")
    # Casilla que el panel declaro antes de arrancar, como login_hint.
    account: Mapped[str] = mapped_column(String(320), default="")
    # Verifier de PKCE. La libreria de Google lo genera al armar la URL de
    # consentimiento y lo exige al canjear el codigo, pero el canje ocurre en
    # otro request: sin guardarlo, Google rechaza con "Missing code verifier".
    code_verifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class TenantProfile(Base):
    """Datos de la empresa que no necesita el motor pero si la operacion.

    Vive en una tabla aparte y no como columnas de ``tenants`` por una razon
    concreta: el prototipo no tiene migraciones, y ``create_all()`` crea tablas
    faltantes pero **no** agrega columnas a una tabla que ya existe. Sumar campos
    a ``tenants`` habria dejado inservible cualquier base ya sembrada, incluida la
    del equipo. Una tabla nueva se crea sola al arrancar y no rompe nada.

    Es tambien donde vive el estado del alta guiada: que paso completo la empresa
    y cuando termino. Guardarlo en el servidor y no en el navegador es lo que hace
    que retomar el alta desde otra maquina funcione.
    """

    __tablename__ = "tenant_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_profile_tenant"),
        Index("ix_tenant_profile_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )

    # -- identidad de la empresa --
    cuit: Mapped[str] = mapped_column(String(20), default="")
    industry: Mapped[str] = mapped_column(String(64), default="")
    size_range: Mapped[str] = mapped_column(String(32), default="")
    province: Mapped[str] = mapped_column(String(64), default="")
    contact_name: Mapped[str] = mapped_column(String(200), default="")
    contact_email: Mapped[str] = mapped_column(String(320), default="")
    contact_phone: Mapped[str] = mapped_column(String(64), default="")

    # -- operacion --
    # Perfil de sensibilidad elegido en el alta. Traduce los tres umbrales
    # numericos a una decision que un socio gerente puede tomar sin saber que es
    # un umbral. "personalizado" marca que se movieron a mano.
    sensitivity: Mapped[str] = mapped_column(String(32), default="equilibrado")
    notify_email: Mapped[str] = mapped_column(String(320), default="")
    notify_min_level: Mapped[str] = mapped_column(String(32), default="riesgoso")
    weekly_digest: Mapped[bool] = mapped_column(Boolean, default=True)

    # -- politica interna, insumo de la explicacion al usuario --
    # Si la empresa declara que nunca cambia datos bancarios por correo, un
    # pedido de cambio por correo es, por politica propia, un fraude.
    bank_changes_by_email: Mapped[bool] = mapped_column(Boolean, default=False)
    payment_verification_note: Mapped[str] = mapped_column(Text, default="")

    # -- privacidad (Ley 25.326) --
    data_owner_email: Mapped[str] = mapped_column(String(320), default="")
    retention_days: Mapped[int] = mapped_column(Integer, default=180)
    accepted_terms_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Cuanto contenido de los correos ve el panel: minimo | intermedio | completo.
    # "intermedio" (el default) muestra asunto y texto anonimizado solo en las
    # alertas; los correos legitimos -las conversaciones- no exponen contenido.
    # Lo decide el propietario; la casilla propia de cada cuenta no se restringe.
    content_visibility: Mapped[str] = mapped_column(String(16), default="intermedio")

    # -- alta guiada --
    onboarding_step: Mapped[int] = mapped_column(Integer, default=0)
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now
    )


class User(Base):
    """Cuenta con acceso al panel del cliente.

    Es distinta de ``Mailbox``: una casilla es una direccion **vigilada** por la
    plataforma, una cuenta es una persona que **entra** al panel. Se confunden con
    facilidad porque en una PyME suelen ser la misma persona, pero no son lo
    mismo: el tecnico del MSP de la Seccion 3.5 administra el panel de treinta
    clientes y no tiene casilla en ninguno.

    La identidad se prueba con contrasena: ``password_hash`` guarda el argon2id
    (ver ``seguridad.py``) y ``None`` significa que la cuenta nunca activo su
    acceso. Las invitaciones no viajan por correo -el prototipo no envia mails-:
    son un link con token que el propietario copia y comparte, y aca vive solo
    el hash de ese token, con su vencimiento.
    """

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_user_tenant_email"),
        Index("ix_user_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    # propietario | administrador | analista | lector
    role: Mapped[str] = mapped_column(String(32), default="administrador")
    # activo | invitado | suspendido
    status: Mapped[str] = mapped_column(String(32), default="activo")
    invited_by: Mapped[str] = mapped_column(String(320), default="")
    # Hash argon2id de la contrasena. None: la cuenta nunca activo su acceso.
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Invitacion pendiente: hash SHA-256 del token del link, y su vencimiento.
    invite_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Casilla vigilada de esta persona, si tiene una. Es el vinculo que habilita
    # la vista de empleado: sobre SU casilla ve el contenido completo, porque son
    # sus propios correos. El tecnico del MSP no tiene casilla y queda en None.
    mailbox_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("mailboxes.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    last_access_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    mailbox: Mapped[Mailbox | None] = relationship()


class AuthSession(Base):
    """Sesion activa de una cuenta.

    El token viaja como ``Authorization: Bearer`` y aca vive **solo su hash**:
    robarse la base no alcanza para robarse una sesion. La busqueda por
    ``token_hash`` es, junto con el lookup del propio ``Tenant``, la unica
    consulta legitima fuera de ``TenantScope``, porque es la que **determina**
    a que tenant pertenece el request.
    """

    __tablename__ = "auth_sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_session_token"),
        Index("ix_session_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # web | extension | cli — para que el panel pueda listar y revocar por origen.
    client: Mapped[str] = mapped_column(String(32), default="web")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    last_used_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship()


class Counterparty(Base):
    """Contraparte declarada por la empresa: proveedor, cliente, banco, organismo.

    Resuelve el **arranque en frio**, que es el problema real de una PyME que se
    da de alta hoy. Las capas 2 y 3 comparan contra lo que el tenant ya vio, y una
    empresa recien conectada no vio nada: sin historial, un dominio homografico no
    se parece a nada conocido y no hay a que compararlo. Declarar en el alta los
    diez proveedores con los que se opera le da a la capa 3 el conjunto de
    dominios legitimos contra el cual medir parecidos desde el primer correo, sin
    esperar noventa dias de trafico.

    El aporte es estrictamente **aditivo** sobre lo observado: un tenant que no
    declara nada se comporta exactamente igual que antes de que esta tabla
    existiera, que es lo que mantiene comparables las metricas del informe.
    """

    __tablename__ = "counterparties"
    __table_args__ = (
        UniqueConstraint("tenant_id", "domain", "email", name="uq_counterparty_tenant_key"),
        Index("ix_counterparty_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Dominio registrable. Es el campo que consume la capa 3.
    domain: Mapped[str] = mapped_column(String(255), default="")
    # Direccion concreta, opcional: sirve para el nombre visible de la capa 3.
    email: Mapped[str] = mapped_column(String(320), default="")
    contact_name: Mapped[str] = mapped_column(String(200), default="")
    # proveedor | cliente | banco | organismo | logistica | servicio
    kind: Mapped[str] = mapped_column(String(32), default="proveedor")
    # Si opera dinero: eleva la atencion sobre pedidos de cambio de datos.
    handles_payments: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    # De donde salio: declarada en el alta o aceptada desde una sugerencia.
    origin: Mapped[str] = mapped_column(String(32), default="declarada")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Notification(Base):
    """Aviso de una alerta critica a una cuenta del tenant (RF-10).

    El fraude BEC se consuma porque quien recibe el correo decide solo: el
    User Research (E3) mostro que la defensa real es que **quien decide el
    pago** se entere a tiempo. Por eso una misma alerta critica se notifica a
    la persona de la casilla atacada y a quienes administran la empresa.

    La notificacion vive en el panel y en la extension; **nunca** viaja como
    enlace dentro de un correo (RF-11: el boton de accion imitado es un vector
    de ataque documentado). Guarda solo referencias, no contenido del correo.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", "message_pk", name="uq_notification_user_msg"),
        Index("ix_notification_tenant_user", "tenant_id", "user_id", "read_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    message_pk: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    level: Mapped[str] = mapped_column(String(32), nullable=False)
    # destinatario | decisor: por que le llega a esta cuenta.
    reason: Mapped[str] = mapped_column(String(32), default="decisor")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class HygieneItem(Base):
    """Respuesta de la verificacion de higiene minima del alta (RF-17).

    El User Research (E5) mostro que la PyME no tiene un "punto de dolor" hasta
    que sufre un incidente, y que lo primero que hace un tecnico al llegar es
    revisar tres o cuatro controles basicos. El alta entrega ese valor desde el
    primer dia: una lista corta, respondida por quien administra, con la
    recomendacion concreta de cada punto pendiente. Es autodeclarada: el
    prototipo opera con permiso de solo lectura sobre el correo y no tiene
    acceso a la consola de administracion de Google Workspace.
    """

    __tablename__ = "hygiene_items"
    __table_args__ = (UniqueConstraint("tenant_id", "item", name="uq_hygiene_tenant_item"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    item: Mapped[str] = mapped_column(String(64), nullable=False)
    # si | no | no_se
    answer: Mapped[str] = mapped_column(String(16), default="no_se")
    actor: Mapped[str] = mapped_column(String(320), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


# Tablas que llevan tenant_id y por lo tanto deben pasar por el filtro de
# tenancy.py. La lista se usa en el test que verifica que ninguna tabla nueva
# quede fuera del aislamiento.
TENANT_SCOPED_TABLES: tuple[type[Base], ...] = (
    Mailbox,
    Message,
    Verdict,
    SenderProfileRow,
    RelationshipRow,
    Feedback,
    AuditLog,
    ConnectorState,
    TenantProfile,
    User,
    Counterparty,
    AuthSession,
    OAuthState,
    Notification,
    HygieneItem,
)
