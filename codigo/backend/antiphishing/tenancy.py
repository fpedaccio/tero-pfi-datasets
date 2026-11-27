"""Aislamiento logico multi-tenant.

La Seccion 3.4 del informe promete que "las politicas de acceso se verifican en
cada capa de la aplicacion, de modo que ni los datos ni los modelos
contextuales de un cliente resultan accesibles para otro". Este modulo es esa
promesa hecha codigo, y ``tests/test_tenancy.py`` es su evidencia.

La estrategia es una sola puerta: nadie consulta las tablas con ``tenant_id``
directamente, todos pasan por ``TenantScope``, que inyecta el filtro en cada
consulta y valida la pertenencia de cada fila que escribe. Se eligio una puerta
explicita antes que un filtro global implicito por eventos de SQLAlchemy porque
el filtro implicito es facil de eludir sin darse cuenta y dificil de auditar,
mientras que la puerta unica se puede demostrar con un test legible.

Una decision de seguridad sutil: leer una fila de otro tenant devuelve ``None``,
exactamente igual que leer una fila inexistente. Los dos casos son
indistinguibles desde afuera a proposito, para no filtrar la existencia de
datos ajenos por diferencia de respuesta.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from antiphishing.config import get_settings
from antiphishing.engine.contracts import Relationship, SenderFeedback, SenderProfile
from antiphishing.ingest.base import PROVEEDORES_DE_CORREO_GRATUITO, Address
from antiphishing.models_db import (
    Base,
    Counterparty,
    Mailbox,
    Message,
    RelationshipRow,
    SenderProfileRow,
    Tenant,
)
from antiphishing.textutil import normalize_name

T = TypeVar("T", bound=Base)


class TenantIsolationError(PermissionError):
    """Se intento escribir o afirmar la pertenencia de una fila ajena."""


class TenantScope:
    """Acceso a datos acotado a un unico tenant."""

    def __init__(self, session: Session, tenant_id: str) -> None:
        if not tenant_id:
            raise ValueError("tenant_id es obligatorio")
        self.session = session
        self.tenant_id = tenant_id

    # -- lectura ---------------------------------------------------------- #

    def select(self, model: type[T]) -> Select[tuple[T]]:
        """Consulta ya filtrada por tenant.

        Si el modelo no tiene ``tenant_id`` es un error de programacion: o la
        tabla no debia ser multi-tenant, o se olvidaron la columna.
        """
        if not hasattr(model, "tenant_id"):
            raise TenantIsolationError(
                f"{model.__name__} no tiene tenant_id: no puede consultarse por scope"
            )
        return select(model).where(model.tenant_id == self.tenant_id)

    def get(self, model: type[T], pk: Any) -> T | None:
        """Trae una fila por clave primaria, solo si pertenece al tenant.

        Devuelve ``None`` tanto si no existe como si es de otro tenant.
        """
        row = self.session.get(model, pk)
        if row is None or getattr(row, "tenant_id", None) != self.tenant_id:
            return None
        return row

    def all(self, stmt: Select[tuple[T]]) -> Sequence[T]:
        return self.session.execute(stmt).scalars().all()

    def first(self, stmt: Select[tuple[T]]) -> T | None:
        return self.session.execute(stmt).scalars().first()

    def scoped(self, stmt: Select[Any], model: type[Base]) -> Select[Any]:
        """Aplica el filtro de tenant a una consulta que no selecciona filas.

        Las consultas agregadas -contar correos por casilla, agrupar alertas- no
        pueden pasar por ``select()``, que devuelve entidades. Sin este metodo la
        unica salida seria escribir el ``where`` a mano contra la sesion, y ahi el
        aislamiento deja de ser una puerta unica y pasa a depender de que nadie se
        olvide del filtro. Esto mantiene la propiedad: el filtro lo pone el scope,
        no quien escribe la consulta.
        """
        if not hasattr(model, "tenant_id"):
            raise TenantIsolationError(
                f"{model.__name__} no tiene tenant_id: no puede acotarse por scope"
            )
        return stmt.where(model.tenant_id == self.tenant_id)  # type: ignore[attr-defined]

    def rows(self, stmt: Select[Any]) -> Sequence[Any]:
        """Ejecuta una consulta ya acotada y devuelve sus filas crudas."""
        return self.session.execute(stmt).all()

    def count(self, model: type[T]) -> int:
        stmt = select(func.count()).select_from(model).where(model.tenant_id == self.tenant_id)
        return int(self.session.execute(stmt).scalar_one())

    # -- escritura -------------------------------------------------------- #

    def add(self, row: T) -> T:
        """Agrega una fila, fijando o validando su ``tenant_id``."""
        current = getattr(row, "tenant_id", None)
        if current is None:
            row.tenant_id = self.tenant_id  # type: ignore[attr-defined]
        elif current != self.tenant_id:
            raise TenantIsolationError(
                f"la fila pertenece al tenant {current!r}, no a {self.tenant_id!r}"
            )
        self.session.add(row)
        return row

    def assert_owned(self, row: Base) -> None:
        """Falla si la fila no es de este tenant. Para puntos de control."""
        if getattr(row, "tenant_id", None) != self.tenant_id:
            raise TenantIsolationError(
                f"{type(row).__name__} no pertenece al tenant {self.tenant_id!r}"
            )

    def flush(self) -> None:
        self.session.flush()

    # -- entidad del tenant ----------------------------------------------- #

    @property
    def tenant(self) -> Tenant:
        tenant = self.session.get(Tenant, self.tenant_id)
        if tenant is None:
            raise LookupError(f"el tenant {self.tenant_id!r} no existe")
        return tenant


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Contexto de request: el tenant y su scope de datos."""

    tenant_id: str
    scope: TenantScope

    @property
    def session(self) -> Session:
        return self.scope.session


class SqlTenantKnowledge:
    """Implementa ``TenantKnowledge`` contra la base.

    Memoriza en memoria las consultas agregadas porque el motor las pide una vez
    por correo, y la evaluacion recorre miles: sin cache, el grafo y el
    histograma del tenant se recalcularian en cada mensaje.
    """

    def __init__(self, scope: TenantScope) -> None:
        self._scope = scope
        self.tenant_id = scope.tenant_id
        self._profiles: dict[str, SenderProfile | None] = {}
        self._relationships: dict[tuple[str, str], Relationship | None] = {}
        self._legit_domains: frozenset[str] | None = None
        self._counterpart_domains: frozenset[str] | None = None
        self._known_domains: frozenset[str] | None = None
        self._display_names: dict[str, frozenset[str]] | None = None
        self._hour_histogram: tuple[int, ...] | None = None
        self._sender_fanout: dict[str, int] | None = None
        self._declared: tuple[Counterparty, ...] | None = None
        self._feedback: dict[str, SenderFeedback] | None = None
        # (remitente, casilla) -> confirmaciones que valen solo en esa casilla.
        self._feedback_por_casilla: dict[tuple[str, str], int] = {}

    # -- capa 1 ----------------------------------------------------------- #

    def sender_profile(self, sender_email: str) -> SenderProfile | None:
        key = sender_email.lower()
        if key in self._profiles:
            return self._profiles[key]

        row = self._scope.first(
            self._scope.select(SenderProfileRow).where(SenderProfileRow.sender_email == key)
        )
        profile = None
        if row is not None:
            histogram = tuple(row.hour_histogram or [0] * 24)
            if len(histogram) != 24:
                histogram = tuple((list(histogram) + [0] * 24)[:24])
            profile = SenderProfile(
                sender_email=row.sender_email,
                message_count=row.message_count,
                first_seen=row.first_seen,
                last_seen=row.last_seen,
                hour_histogram=histogram,
                mean_gap_hours=row.mean_gap_hours,
                mailers=dict(row.mailers or {}),
                signature_shingles=frozenset(row.signature_shingles or ()),
                reply_to_domains=frozenset(row.reply_to_domains or ()),
                display_names=frozenset(row.display_names or ()),
            )
        self._profiles[key] = profile
        return profile

    # -- capa 2 ----------------------------------------------------------- #

    def sender_feedback(
        self, sender_email: str, mailbox: str | None = None
    ) -> SenderFeedback | None:
        """Reportes y confirmaciones de la empresa sobre un remitente (RF-11).

        **Reportar y confirmar no se agregan igual, y esa asimetria es la que
        cierra el agujero que tenia este metodo.**

        Un reporte de fraude cuenta para toda la empresa, lo haya hecho quien lo
        haya hecho: acusar es barato y el costo de equivocarse es que Tero mire
        con mas atencion algo que estaba bien.

        Una confirmacion de legitimidad **apaga** senales, asi que solo cuenta
        si esta vigente -ni revocada ni vencida- y si su alcance alcanza a este
        correo: las de ``scope="empresa"`` valen siempre; las de
        ``scope="usuario"`` valen unicamente dentro de la casilla que las
        escribio, que es lo que `mailbox` desempata.

        Antes esto agregaba todo junto, por tenant, sin mirar autor, alcance ni
        vencimiento. Un atacante con la casilla de menor privilegio tomada se
        mandaba un correo, apretaba "Es legitimo" y apagaba la novedad de su
        propio dominio para toda la empresa. Ahora esa confirmacion no sale de
        la casilla que ya tenia.

        Se agrega una sola vez por instancia: el feedback de una empresa son
        decenas de filas, no miles, y el motor lo consulta por cada correo.
        """
        if self._feedback is None:
            from antiphishing.models_db import Feedback, Message

            stmt = (
                self._scope.select(Feedback)
                .join(Message, Message.id == Feedback.message_pk)
                # Defensa en profundidad: el correo tambien tiene que ser del
                # tenant, aunque la API ya impide dejar feedback sobre uno ajeno.
                .where(Message.tenant_id == self.tenant_id)
                .add_columns(Message.sender_email, Message.mailbox)
            )
            # remitente -> [reportes, confirmaciones de empresa]
            totales: dict[str, list[int]] = {}
            # (remitente, casilla) -> confirmaciones de esa casilla
            por_casilla: dict[tuple[str, str], int] = {}

            for feedback, sender, buzon in self._scope.session.execute(stmt).all():
                clave = (sender or "").lower()
                par = totales.setdefault(clave, [0, 0])
                if feedback.action == "reportar":
                    par[0] += 1
                elif feedback.action == "legitimo" and feedback.is_active:
                    if feedback.scope == "empresa":
                        par[1] += 1
                    else:
                        casilla = (buzon or "").lower()
                        por_casilla[(clave, casilla)] = (
                            por_casilla.get((clave, casilla), 0) + 1
                        )

            self._feedback = {
                clave: SenderFeedback(reported=r, confirmed_legitimate=c)
                for clave, (r, c) in totales.items()
                if r or c
            }
            self._feedback_por_casilla = por_casilla

        clave = sender_email.lower()
        base = self._feedback.get(clave)
        propias = (
            self._feedback_por_casilla.get((clave, (mailbox or "").lower()), 0)
            if mailbox
            else 0
        )
        if not propias:
            return base
        return SenderFeedback(
            reported=base.reported if base else 0,
            confirmed_legitimate=(base.confirmed_legitimate if base else 0) + propias,
        )

    def relationship(self, sender_email: str, recipient_email: str) -> Relationship | None:
        key = (sender_email.lower(), recipient_email.lower())
        if key in self._relationships:
            return self._relationships[key]

        sender, recipient = key
        row = self._scope.first(
            self._scope.select(RelationshipRow).where(
                RelationshipRow.sender_email == sender,
                RelationshipRow.recipient_email == recipient,
            )
        )
        result = None
        if row is not None:
            reverse = self._scope.first(
                self._scope.select(RelationshipRow).where(
                    RelationshipRow.sender_email == recipient,
                    RelationshipRow.recipient_email == sender,
                )
            )
            result = Relationship(
                sender_email=row.sender_email,
                recipient_email=row.recipient_email,
                message_count=row.message_count,
                first_seen=row.first_seen,
                last_seen=row.last_seen,
                reverse_count=reverse.message_count if reverse else 0,
                shared_neighbors=max(0, self._fanout(sender) - 1),
            )
        self._relationships[key] = result
        return result

    def _fanout(self, sender_email: str) -> int:
        """A cuantas casillas distintas del tenant le escribio este remitente.

        Un proveedor real suele hablar con varias personas de la empresa; un
        impostor apunta a una sola. Es una senal de la capa 2 mas robusta que la
        antiguedad del vinculo por si sola.
        """
        if self._sender_fanout is None:
            rows = self._scope.all(
                self._scope.select(RelationshipRow)  # type: ignore[arg-type]
            )
            fanout: dict[str, int] = {}
            for row in rows:
                fanout[row.sender_email] = fanout.get(row.sender_email, 0) + 1
            self._sender_fanout = fanout
        return self._sender_fanout.get(sender_email.lower(), 0)

    # -- capa 3 ----------------------------------------------------------- #

    def legitimate_domains(self) -> frozenset[str]:
        if self._legit_domains is None:
            tenant = self._scope.tenant
            domains = {d.lower() for d in (tenant.domains or []) if d}
            # Los dominios de las casillas internas tambien son propios.
            for mailbox in self._scope.all(self._scope.select(Mailbox)):
                domain = Address(email=mailbox.email).registrable_domain
                if domain:
                    domains.add(domain)
            self._legit_domains = frozenset(domains)
        return self._legit_domains

    def declared_counterparties(self) -> tuple[Counterparty, ...]:
        """Contrapartes que la empresa declaro en el alta guiada.

        Son la respuesta al arranque en frio: un tenant recien conectado no tiene
        historial, y sin historial la capa 3 no tiene contra que medir el parecido
        de un dominio. Lo declarado cubre ese hueco desde el primer correo.
        """
        if self._declared is None:
            self._declared = tuple(self._scope.all(self._scope.select(Counterparty)))
        return self._declared

    def counterpart_domains(self) -> frozenset[str]:
        if self._counterpart_domains is None:
            rows = self._scope.all(
                self._scope.select(SenderProfileRow).where(
                    SenderProfileRow.is_counterpart.is_(True)
                )
            )
            domains = set()
            for row in rows:
                domain = Address(email=row.sender_email).registrable_domain
                # Un proveedor de correo gratuito no identifica a una
                # organizacion: que tres personas escriban seguido desde Gmail no
                # convierte a gmail.com en una contraparte conocida de la empresa,
                # y tratarlo asi apagaba dos capas sobre cualquier correo enviado
                # desde Gmail. Ver PROVEEDORES_DE_CORREO_GRATUITO.
                if domain and domain not in PROVEEDORES_DE_CORREO_GRATUITO:
                    domains.add(domain)

            # Lo declarado se suma a lo observado. Es estrictamente aditivo: un
            # tenant que no declara nada obtiene el mismo conjunto que antes de
            # que existiera esta tabla, y por eso las metricas del informe -que
            # se miden sobre el buzon sintetico, que no declara contrapartes-
            # siguen siendo comparables.
            for row in self.declared_counterparties():
                candidato = row.domain or Address(email=row.email).registrable_domain
                # Lo mismo vale para lo declarado a mano: declarar "gmail.com"
                # como contraparte volveria conocido a todo Gmail del planeta.
                if candidato and candidato.lower() not in PROVEEDORES_DE_CORREO_GRATUITO:
                    domains.add(candidato.lower())

            self._counterpart_domains = frozenset(domains - self.legitimate_domains())
        return self._counterpart_domains

    def known_sender_domains(self) -> frozenset[str]:
        """Todo dominio que alguna vez escribio al tenant, por frecuente que sea."""
        if self._known_domains is None:
            domains = set()
            for row in self._scope.all(self._scope.select(SenderProfileRow)):
                domain = Address(email=row.sender_email).registrable_domain
                if domain:
                    domains.add(domain)
            # Declarar un proveedor es decir "espero correo de ellos": su primer
            # mensaje no deberia contarse como dominio nunca visto. La senal que
            # se pierde ahi es la que la empresa ya descarto a mano; la que se
            # gana es que un homografo de ese dominio ahora tiene contra que
            # compararse, que es la deteccion que importa.
            for row in self.declared_counterparties():
                candidato = row.domain or Address(email=row.email).registrable_domain
                # Lo mismo vale para lo declarado a mano: declarar "gmail.com"
                # como contraparte volveria conocido a todo Gmail del planeta.
                if candidato and candidato.lower() not in PROVEEDORES_DE_CORREO_GRATUITO:
                    domains.add(candidato.lower())
            self._known_domains = frozenset(domains)
        return self._known_domains

    def history_volume(self) -> int:
        """Cantidad de correos historicos observados para este tenant."""
        return sum(self.tenant_hour_histogram())

    def known_display_names(self) -> dict[str, frozenset[str]]:
        """Nombre visible normalizado -> direcciones que lo usaron legitimamente."""
        if self._display_names is None:
            index: dict[str, set[str]] = {}

            for mailbox in self._scope.all(self._scope.select(Mailbox)):
                key = normalize_name(mailbox.display_name)
                if key:
                    index.setdefault(key, set()).add(mailbox.email.lower())

            for row in self._scope.all(self._scope.select(SenderProfileRow)):
                for display in row.display_names or ():
                    key = normalize_name(display)
                    if key:
                        index.setdefault(key, set()).add(row.sender_email.lower())

            # El contacto declarado de un proveedor: si manana llega un correo
            # firmado con ese nombre desde otra direccion, la capa 3 lo ve.
            for row in self.declared_counterparties():
                if not row.email:
                    continue
                for nombre in (row.contact_name, row.name):
                    key = normalize_name(nombre)
                    if key:
                        index.setdefault(key, set()).add(row.email.lower())

            self._display_names = {k: frozenset(v) for k, v in index.items()}
        return self._display_names

    # -- capa 4 ----------------------------------------------------------- #

    def tenant_hour_histogram(self) -> Sequence[int]:
        if self._hour_histogram is None:
            rows = self._scope.all(
                self._scope.select(SenderProfileRow)  # type: ignore[arg-type]
            )
            histogram = [0] * 24
            for row in rows:
                for hour, count in enumerate((row.hour_histogram or [])[:24]):
                    histogram[hour] += int(count or 0)
            self._hour_histogram = tuple(histogram)
        return self._hour_histogram

    def messages_from_sender_within(
        self, sender_email: str, before: datetime, window: timedelta
    ) -> int:
        stmt = self._scope.select(Message).where(
            Message.sender_email == sender_email.lower(),
            Message.received_at >= before - window,
            Message.received_at < before,
        )
        return len(self._scope.all(stmt))

    def business_hours(self) -> tuple[int, int]:
        try:
            tenant = self._scope.tenant
            return (tenant.business_hours_start, tenant.business_hours_end)
        except LookupError:
            settings = get_settings()
            return (settings.business_hours_start, settings.business_hours_end)
