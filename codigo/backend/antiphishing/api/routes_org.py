"""Organizacion del cliente: empresa, casillas, cuentas, contexto y alta guiada.

Este modulo cubre el hueco que separaba al prototipo de una plataforma que una
PyME pueda usar: hasta aca, la unica forma de dar de alta un cliente era correr
``make seed``, y la unica forma de agregar una casilla era editar
``seed/specs.py`` y volver a sembrar. La Seccion 3.3 del informe pide un panel
con "gestion de usuarios"; esto es esa gestion, mas lo que el alta necesita
alrededor.

Tres ideas atraviesan el modulo.

**El alta guiada se deriva de los datos, no de un casillero.** El estado de cada
paso se calcula preguntandole a la base -¿hay casillas?, ¿hay contrapartes?,
¿hay correo ingerido?- en lugar de leer una bandera que alguien marco. Un
checklist que puede decir "listo" sobre algo que no esta hecho no sirve para
nada, y en un alta autoasistida es justo lo que hace que el cliente crea que
esta protegido cuando no lo esta.

**Declarar contrapartes es configurar el motor, no llenar una agenda.** Las
capas 2 y 3 comparan contra lo que el tenant ya vio; una empresa que se conecta
hoy no vio nada. Lo que se declara en el alta entra a ``SqlTenantKnowledge`` y le
da a la capa 3 dominios legitimos contra los cuales medir parecidos desde el
primer correo. Por eso el paso existe y por eso la pantalla explica para que es.

**Casilla y cuenta no son lo mismo.** Una casilla es una direccion vigilada; una
cuenta es una persona que entra al panel. Se confunden porque en una PyME chica
suelen coincidir, pero el tecnico del MSP de la Seccion 3.5 administra treinta
clientes y no tiene casilla en ninguno.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from antiphishing.api.deps import get_config, get_pipeline, get_scope, requiere_rol
from antiphishing.api.routes_auth import crear_sesion, user_out
from antiphishing.api.schemas import (
    UMBRALES_POR_PERFIL,
    AltaDeEmpresaOut,
    CounterpartyImportIn,
    CounterpartyIn,
    CounterpartyOut,
    CounterpartySuggestion,
    DeleteTenantIn,
    InvitacionCreadaOut,
    MailboxImportIn,
    MailboxImportOut,
    MailboxIn,
    MailboxOut,
    OnboardingCheck,
    OnboardingIn,
    OnboardingOut,
    TenantCreate,
    TenantProfileIn,
    TenantProfileOut,
    ThresholdsOut,
    UserIn,
    UserOut,
)
from antiphishing.config import RiskLevel, Settings
from antiphishing.db import get_db
from antiphishing.ingest.base import Address
from antiphishing.models_db import (
    TENANT_SCOPED_TABLES,
    AuditLog,
    AuthSession,
    Counterparty,
    Mailbox,
    Message,
    SenderProfileRow,
    Tenant,
    TenantProfile,
    User,
    Verdict,
)
from antiphishing.pipeline import AnalysisPipeline, tenant_thresholds
from antiphishing.seguridad import generar_token, hashear_contrasena
from antiphishing.tenancy import TenantScope

router = APIRouter(tags=["organizacion"])

# Pasos del alta guiada. El numero vive aca y no en el frontend para que la
# barra de progreso no pueda quedar desincronizada de la logica que la calcula.
PASOS_DE_ALTA = 6


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #


def _slug(texto: str) -> str:
    """Identificador legible a partir del nombre de la empresa.

    Se prefiere ``tenant-distribuidora-andina`` a un UUID porque el id aparece en
    el header ``X-Tenant-Id`` de cada request y en el conmutador de la demo, y un
    identificador que se lee es un identificador que se puede depurar en vivo.
    Que sea adivinable no agrega riesgo aca: el aislamiento no depende de que el
    id sea secreto, y con autenticacion el tenant saldra de la sesion y no de un
    dato que el cliente elige.
    """
    normal = unicodedata.normalize("NFKD", texto)
    ascii_only = normal.encode("ascii", "ignore").decode("ascii").lower()
    limpio = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    return limpio[:48] or "empresa"


def _id_disponible(session: Session, base: str) -> str:
    """Primer identificador libre de la forma ``tenant-<slug>[-n]``."""
    candidato = f"tenant-{base}"
    if session.get(Tenant, candidato) is None:
        return candidato
    for sufijo in range(2, 100):
        alternativo = f"tenant-{base}-{sufijo}"
        if session.get(Tenant, alternativo) is None:
            return alternativo
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Ya existe demasiadas empresas con ese nombre. Elegi otro.",
    )


def _normalizar_dominios(dominios: list[str]) -> list[str]:
    """Deja los dominios en la forma que espera la capa 3.

    Acepta lo que la gente escribe -``https://andina.com.ar/``, ``@andina.com.ar``,
    ``Andina.com.ar``- y devuelve ``andina.com.ar``. Un dominio mal escrito no es
    cosmetico: es la referencia contra la que la capa 3 mide los parecidos, asi
    que un espacio de mas apaga la deteccion de homografos del dominio propio.
    """
    resultado: list[str] = []
    for bruto in dominios:
        limpio = (bruto or "").strip().lower()
        limpio = re.sub(r"^[a-z]+://", "", limpio)
        limpio = limpio.split("/", 1)[0]
        limpio = limpio.rsplit("@", 1)[-1]
        limpio = limpio.strip(". ")
        if limpio and "." in limpio and limpio not in resultado:
            resultado.append(limpio)
    return resultado


def _perfil(scope: TenantScope) -> TenantProfile:
    """Perfil del tenant, creandolo vacio si todavia no existe.

    Los tenants sembrados por ``make seed`` no tienen perfil, y pedir que el
    equipo vuelva a sembrar para poder abrir la pantalla de la empresa seria
    hacer que una mejora rompa la demo.
    """
    fila = scope.first(scope.select(TenantProfile))
    if fila is None:
        fila = TenantProfile()
        scope.add(fila)
        scope.flush()
    return fila


def _mailbox_out(
    row: Mailbox, dominios: set[str], metricas: dict[str, tuple[int, int]]
) -> MailboxOut:
    total, alertas = metricas.get(row.email, (0, 0))
    return MailboxOut(
        id=row.id,
        email=row.email,
        display_name=row.display_name or "",
        role=row.role or "empleado",
        is_high_value=row.is_high_value,
        messages=total,
        alerts=alertas,
        domain_outside_tenant=bool(dominios)
        and (Address(email=row.email).registrable_domain or "") not in dominios,
    )


def _metricas_por_casilla(scope: TenantScope) -> dict[str, tuple[int, int]]:
    """Correos y alertas por casilla, en dos consultas agregadas.

    Se hace con ``GROUP BY`` y no trayendo los correos a memoria porque la tabla
    de empleados se abre con la bandeja entera cargada: con 3.200 correos
    sembrados, contar en Python es traer 3.200 filas para mostrar cinco numeros.
    """
    totales = scope.rows(
        scope.scoped(
            select(Message.mailbox, func.count(Message.id))
            .where(Message.is_history.is_(False))
            .group_by(Message.mailbox),
            Message,
        )
    )
    alertas = scope.rows(
        scope.scoped(
            select(Message.mailbox, func.count(Verdict.id))
            .join(Verdict, Verdict.message_pk == Message.id)
            .where(Message.is_history.is_(False), Verdict.level != RiskLevel.CLEAN)
            .group_by(Message.mailbox),
            Message,
        )
    )
    mapa_alertas = {casilla: int(cantidad) for casilla, cantidad in alertas}
    return {casilla: (int(cantidad), mapa_alertas.get(casilla, 0)) for casilla, cantidad in totales}


def _auditar(scope: TenantScope, action: str, target: str, detail: dict, *, actor: str) -> None:
    # El actor es obligatorio y sale de la sesion: un registro de auditoria que
    # dice "administrador" en cada fila no puede responder quien hizo que.
    scope.add(AuditLog(actor=actor, action=action, target=target, detail=detail))


# --------------------------------------------------------------------------- #
# Alta guiada
# --------------------------------------------------------------------------- #


def _checklist(scope: TenantScope, perfil: TenantProfile) -> list[OnboardingCheck]:
    """Estado real de cada requisito del alta, leido de la base.

    Cada linea responde una pregunta sobre los datos. Ninguna lee una bandera de
    "ya lo hice": si alguien borra todas las casillas, el paso vuelve a estar
    pendiente, que es la verdad.
    """
    tenant = scope.tenant
    casillas = scope.count(Mailbox)
    contrapartes = scope.count(Counterparty)
    cuentas = scope.count(User)
    correos = int(
        scope.session.execute(scope.scoped(select(func.count(Message.id)), Message)).scalar_one()
    )

    return [
        OnboardingCheck(
            key="empresa",
            label="Datos de la empresa",
            done=bool(tenant.name and tenant.domains),
            detail=(
                f"{tenant.name} · {', '.join(tenant.domains or ())}"
                if tenant.domains
                else "Falta declarar al menos un dominio propio"
            ),
        ),
        OnboardingCheck(
            key="casillas",
            label="Casillas a proteger",
            done=casillas > 0,
            detail=(
                f"{casillas} casilla(s) cargada(s)"
                if casillas
                else "Sin casillas: el motor no sabe a quien protege"
            ),
        ),
        OnboardingCheck(
            key="contexto",
            label="Contrapartes de confianza",
            done=contrapartes > 0,
            detail=(
                f"{contrapartes} contraparte(s) declarada(s)"
                if contrapartes
                else "Sin contrapartes, la capa 3 arranca sin referencia"
            ),
            optional=True,
        ),
        OnboardingCheck(
            key="correo",
            label="Origen de correo",
            done=correos > 0,
            detail=(
                f"{correos} correo(s) ingerido(s)"
                if correos
                else "Todavia no ingreso ningun correo"
            ),
        ),
        OnboardingCheck(
            key="sensibilidad",
            label="Sensibilidad de las alertas",
            done=tenant.threshold_suspicious is not None,
            detail=f"Perfil {perfil.sensitivity}",
        ),
        OnboardingCheck(
            key="privacidad",
            label="Responsable de datos y conservacion",
            done=perfil.accepted_terms_at is not None,
            detail=(
                f"Aceptado el {perfil.accepted_terms_at:%d/%m/%Y}"
                if perfil.accepted_terms_at
                else "Falta confirmar el tratamiento de datos (Ley 25.326)"
            ),
        ),
        OnboardingCheck(
            key="cuentas",
            label="Cuentas con acceso al panel",
            done=cuentas > 0,
            detail=f"{cuentas} cuenta(s)" if cuentas else "Sin cuentas cargadas",
            optional=True,
        ),
    ]


def _onboarding_out(scope: TenantScope, perfil: TenantProfile) -> OnboardingOut:
    return OnboardingOut(
        step=perfil.onboarding_step,
        total_steps=PASOS_DE_ALTA,
        completed=perfil.onboarding_completed_at is not None,
        completed_at=perfil.onboarding_completed_at,
        checklist=_checklist(scope, perfil),
    )


def _perfil_out(scope: TenantScope, settings: Settings) -> TenantProfileOut:
    tenant = scope.tenant
    perfil = _perfil(scope)
    suspicious, risky, critical = tenant_thresholds(scope, settings)

    return TenantProfileOut(
        id=tenant.id,
        name=tenant.name,
        domains=list(tenant.domains or ()),
        plan=tenant.plan,
        business_hours=[tenant.business_hours_start, tenant.business_hours_end],
        created_at=tenant.created_at,
        cuit=perfil.cuit,
        industry=perfil.industry,
        size_range=perfil.size_range,
        province=perfil.province,
        contact_name=perfil.contact_name,
        contact_email=perfil.contact_email,
        contact_phone=perfil.contact_phone,
        sensitivity=perfil.sensitivity,
        notify_email=perfil.notify_email,
        notify_min_level=perfil.notify_min_level,
        weekly_digest=perfil.weekly_digest,
        bank_changes_by_email=perfil.bank_changes_by_email,
        payment_verification_note=perfil.payment_verification_note,
        data_owner_email=perfil.data_owner_email,
        retention_days=perfil.retention_days,
        accepted_terms_at=perfil.accepted_terms_at,
        content_visibility=perfil.content_visibility,
        thresholds=ThresholdsOut(
            suspicious=suspicious,
            risky=risky,
            critical=critical,
            weights={f"capa_{numero}": peso for numero, peso in settings.layer_weights.items()},
        ),
        onboarding=_onboarding_out(scope, perfil),
        counts={
            "casillas": scope.count(Mailbox),
            "cuentas": scope.count(User),
            "contrapartes": scope.count(Counterparty),
            "correos": int(
                scope.session.execute(
                    scope.scoped(select(func.count(Message.id)), Message)
                ).scalar_one()
            ),
        },
    )


# --------------------------------------------------------------------------- #
# Empresa
# --------------------------------------------------------------------------- #


@router.post("/tenants", response_model=AltaDeEmpresaOut, status_code=status.HTTP_201_CREATED)
def create_tenant(
    payload: TenantCreate,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_config),
) -> AltaDeEmpresaOut:
    """Da de alta una empresa nueva, con su propietario ya logueado.

    No esta acotado a un tenant porque es el endpoint que **crea** uno: es la
    unica operacion del sistema que no puede pasar por ``TenantScope``, por la
    misma razon por la que no se puede pedir la llave de una casa desde adentro.
    Todo lo que escribe despues -perfil, casillas, cuenta del propietario- si
    pasa por el scope del tenant recien creado.

    Devuelve ademas un token de sesion: los pasos 2 a 6 del alta llaman
    endpoints que exigen sesion, y sin auto-login el alta moriria en el paso 1.
    """
    dominios = _normalizar_dominios(payload.domains)
    if not dominios:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Hace falta al menos un dominio propio valido (ej. miempresa.com.ar). "
                "Es la referencia con la que el motor detecta dominios que lo imitan."
            ),
        )

    tenant_id = _id_disponible(session, _slug(payload.name))
    tenant = Tenant(
        id=tenant_id,
        name=payload.name.strip(),
        domains=dominios,
        plan=payload.plan,
        business_hours_start=payload.business_hours_start,
        business_hours_end=payload.business_hours_end,
        # El alta arranca con el perfil equilibrado ya escrito y no en nulo: si
        # quedaran nulos, el tenant heredaria los umbrales globales del proceso y
        # cambiar AP_THRESHOLD_* moveria en silencio la escala de un cliente que
        # nunca la configuro.
        threshold_suspicious=UMBRALES_POR_PERFIL["equilibrado"][0],
        threshold_risky=UMBRALES_POR_PERFIL["equilibrado"][1],
        threshold_critical=UMBRALES_POR_PERFIL["equilibrado"][2],
    )
    session.add(tenant)
    session.flush()

    scope = TenantScope(session, tenant_id)
    scope.add(
        TenantProfile(
            cuit=payload.cuit.strip(),
            industry=payload.industry.strip(),
            size_range=payload.size_range.strip(),
            province=payload.province.strip(),
            contact_name=payload.contact_name.strip(),
            contact_email=payload.contact_email.strip().lower(),
            contact_phone=payload.contact_phone.strip(),
            onboarding_step=1,
        )
    )

    # Quien da de alta la empresa queda como propietario **con acceso real**:
    # una empresa sin ninguna cuenta que pueda entrar es una empresa que nadie
    # puede administrar.
    propietario = User(
        email=payload.contact_email.strip().lower(),
        full_name=payload.contact_name.strip(),
        role="propietario",
        status="activo",
        password_hash=hashear_contrasena(payload.password),
    )
    scope.add(propietario)
    session.flush()
    token, _ = crear_sesion(session, propietario, settings)

    _auditar(
        scope,
        "empresa:alta",
        tenant_id,
        {"nombre": tenant.name, "dominios": dominios},
        actor=propietario.email,
    )
    session.commit()

    return AltaDeEmpresaOut(
        perfil=_perfil_out(scope, settings),
        token=token,
        usuario=user_out(propietario),
    )


@router.get("/tenant", response_model=TenantProfileOut)
def get_tenant_profile(
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> TenantProfileOut:
    """Perfil completo de la empresa activa. Datos de configuracion: rol administrador."""
    salida = _perfil_out(scope, settings)
    scope.session.commit()
    return salida


@router.put("/tenant", response_model=TenantProfileOut)
def update_tenant_profile(
    payload: TenantProfileIn,
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
    usuario: User = Depends(requiere_rol("administrador")),
) -> TenantProfileOut:
    """Actualiza los campos enviados del perfil de la empresa.

    Cambiar el perfil de sensibilidad reescribe los tres umbrales y **reevalua la
    bandeja**, igual que la pantalla de ajustes: si la empresa dice "avisame de
    mas" y la bandeja sigue mostrando lo de antes, el control parece no funcionar.
    """
    tenant = scope.tenant
    perfil = _perfil(scope)
    cambios = payload.model_dump(exclude_unset=True)
    if not cambios:
        return _perfil_out(scope, settings)

    if "name" in cambios and cambios["name"]:
        tenant.name = cambios["name"].strip()
    if "domains" in cambios and cambios["domains"] is not None:
        dominios = _normalizar_dominios(cambios["domains"])
        if not dominios:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="La empresa tiene que conservar al menos un dominio propio valido.",
            )
        tenant.domains = dominios
    if "plan" in cambios and cambios["plan"]:
        tenant.plan = cambios["plan"]

    inicio = cambios.get("business_hours_start", tenant.business_hours_start)
    fin = cambios.get("business_hours_end", tenant.business_hours_end)
    if inicio is not None and fin is not None:
        if inicio >= fin:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="La hora de inicio del horario laboral debe ser menor que la de fin.",
            )
        tenant.business_hours_start = inicio
        tenant.business_hours_end = fin

    for campo in (
        "cuit",
        "industry",
        "size_range",
        "province",
        "contact_name",
        "contact_email",
        "contact_phone",
        "notify_email",
        "notify_min_level",
        "weekly_digest",
        "bank_changes_by_email",
        "payment_verification_note",
        "data_owner_email",
        "retention_days",
    ):
        if campo in cambios and cambios[campo] is not None:
            valor = cambios[campo]
            setattr(perfil, campo, valor.strip() if isinstance(valor, str) else valor)

    if cambios.get("accept_terms"):
        perfil.accepted_terms_at = datetime.now()

    if cambios.get("content_visibility"):
        # Cuanto contenido ven las demas cuentas es una decision sobre la
        # privacidad de los empleados: la toma el propietario, no un administrador.
        if usuario.role != "propietario":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="El nivel de visibilidad de contenido lo decide el propietario.",
            )
        if perfil.content_visibility != cambios["content_visibility"]:
            _auditar(
                scope,
                "empresa:visibilidad",
                tenant.id,
                {"nivel": cambios["content_visibility"]},
                actor=usuario.email,
            )
        perfil.content_visibility = cambios["content_visibility"]

    reevaluados = 0
    if "sensitivity" in cambios and cambios["sensitivity"]:
        perfil.sensitivity = cambios["sensitivity"]
        umbrales = UMBRALES_POR_PERFIL.get(perfil.sensitivity)
        if umbrales is not None:
            tenant.threshold_suspicious, tenant.threshold_risky, tenant.threshold_critical = (
                umbrales
            )
            scope.session.flush()
            refrescado = AnalysisPipeline(scope, engine=pipeline.engine)
            reevaluados = refrescado.score_pending(overwrite=True)

    _auditar(
        scope,
        "empresa:actualizar",
        tenant.id,
        {"campos": sorted(cambios), "reevaluados": reevaluados},
        actor=usuario.email,
    )
    scope.session.commit()
    return _perfil_out(scope, settings)


@router.delete("/tenant", status_code=status.HTTP_200_OK)
def delete_tenant(
    payload: DeleteTenantIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("propietario")),
) -> dict:
    """Elimina la empresa y todos sus datos.

    Recorre ``TENANT_SCOPED_TABLES`` en lugar de confiar en el borrado en cascada
    de la base. La cascada solo alcanza a las tablas que declaran clave foranea
    contra ``tenants``, y varias -perfiles de remitente, aristas del grafo,
    auditoria- llevan ``tenant_id`` sin foranea: con cascada sola quedarian filas
    huerfanas con el historial de un cliente borrado, que es exactamente lo que
    una politica de conservacion no puede permitir. Usar el registro que ya
    existe para el aislamiento significa ademas que una tabla nueva queda cubierta
    por este borrado el mismo dia que se agrega.
    """
    tenant = scope.tenant
    if payload.confirm_name.strip() != tenant.name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Para confirmar hay que escribir el nombre exacto de la empresa: '{tenant.name}'."
            ),
        )

    borradas: dict[str, int] = {}
    for modelo in TENANT_SCOPED_TABLES:
        filas = scope.all(scope.select(modelo))
        for fila in filas:
            scope.session.delete(fila)
        if filas:
            borradas[modelo.__tablename__] = len(filas)

    scope.session.delete(tenant)
    scope.session.commit()
    return {"deleted": tenant.id, "rows": borradas}


@router.get("/onboarding", response_model=OnboardingOut)
def get_onboarding(scope: TenantScope = Depends(get_scope)) -> OnboardingOut:
    perfil = _perfil(scope)
    salida = _onboarding_out(scope, perfil)
    scope.session.commit()
    return salida


@router.put("/onboarding", response_model=OnboardingOut)
def update_onboarding(
    payload: OnboardingIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> OnboardingOut:
    """Guarda el avance del alta en el servidor.

    Se persiste aca y no en el navegador para que el alta se pueda retomar desde
    otra maquina: en una PyME es habitual que el gerente empiece y el tecnico del
    MSP termine.
    """
    perfil = _perfil(scope)
    if payload.step is not None:
        perfil.onboarding_step = min(payload.step, PASOS_DE_ALTA)
    if payload.complete:
        perfil.onboarding_completed_at = datetime.now()
        perfil.onboarding_step = PASOS_DE_ALTA
        _auditar(scope, "alta:completada", scope.tenant_id, {}, actor=usuario.email)
    salida = _onboarding_out(scope, perfil)
    scope.session.commit()
    return salida


# --------------------------------------------------------------------------- #
# Casillas (empleados)
# --------------------------------------------------------------------------- #


@router.get("/mailboxes", response_model=list[MailboxOut])
def list_mailboxes(scope: TenantScope = Depends(get_scope)) -> list[MailboxOut]:
    """Casillas vigiladas del tenant, con su volumen y sus alertas."""
    dominios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    metricas = _metricas_por_casilla(scope)
    return [
        _mailbox_out(row, dominios, metricas)
        for row in scope.all(scope.select(Mailbox).order_by(Mailbox.email))
    ]


@router.post("/mailboxes", response_model=MailboxOut, status_code=status.HTTP_201_CREATED)
def create_mailbox(
    payload: MailboxIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> MailboxOut:
    existente = scope.first(scope.select(Mailbox).where(Mailbox.email == payload.email))
    if existente is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"La casilla {payload.email} ya esta cargada.",
        )

    fila = Mailbox(
        email=payload.email,
        display_name=payload.display_name.strip(),
        role=payload.role.strip() or "empleado",
        is_high_value=payload.is_high_value,
    )
    scope.add(fila)
    _auditar(scope, "casilla:alta", payload.email, {"rol": fila.role}, actor=usuario.email)
    scope.session.commit()

    dominios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    return _mailbox_out(fila, dominios, _metricas_por_casilla(scope))


@router.put("/mailboxes/{mailbox_id}", response_model=MailboxOut)
def update_mailbox(
    mailbox_id: int,
    payload: MailboxIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> MailboxOut:
    fila = scope.get(Mailbox, mailbox_id)
    if fila is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Casilla no encontrada.")

    duplicada = scope.first(
        scope.select(Mailbox).where(Mailbox.email == payload.email, Mailbox.id != mailbox_id)
    )
    if duplicada is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya hay otra casilla con la direccion {payload.email}.",
        )

    fila.email = payload.email
    fila.display_name = payload.display_name.strip()
    fila.role = payload.role.strip() or "empleado"
    fila.is_high_value = payload.is_high_value
    _auditar(scope, "casilla:actualizar", fila.email, {"rol": fila.role}, actor=usuario.email)
    scope.session.commit()

    dominios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    return _mailbox_out(fila, dominios, _metricas_por_casilla(scope))


@router.delete("/mailboxes/{mailbox_id}")
def delete_mailbox(
    mailbox_id: int,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> dict:
    """Deja de vigilar una casilla.

    Los correos ya ingeridos **no** se borran: son el historial que sostiene los
    perfiles de la capa 1 y el grafo de la capa 2, y borrarlos degradaria la
    deteccion sobre el resto de la empresa. Quien quiera eliminar los datos usa la
    politica de conservacion, que es una decision distinta y con otra pantalla.
    """
    fila = scope.get(Mailbox, mailbox_id)
    if fila is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Casilla no encontrada.")

    email = fila.email
    scope.session.delete(fila)
    _auditar(scope, "casilla:baja", email, {}, actor=usuario.email)
    scope.session.commit()
    return {"deleted": email}


@router.post("/mailboxes/import", response_model=MailboxImportOut)
def import_mailboxes(
    payload: MailboxImportIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> MailboxImportOut:
    """Alta masiva de casillas desde texto pegado.

    Lo que no se pudo interpretar vuelve en ``rejected`` en lugar de abortar todo:
    una lista de veinte casillas con una linea rota tiene que dar de alta las
    diecinueve buenas y decir cual fallo, no rechazar las veinte.
    """
    existentes = {row.email: row for row in scope.all(scope.select(Mailbox))}
    creadas = 0
    actualizadas = 0
    rechazadas: list[str] = []

    for linea_bruta in payload.text.splitlines():
        linea = linea_bruta.strip().strip(",;")
        if not linea or linea.startswith("#"):
            continue

        rol = payload.default_role
        # Un separador final permite "Nombre <mail>, administracion".
        for separador in (",", ";", "\t"):
            if separador in linea:
                partes = [p.strip() for p in linea.split(separador) if p.strip()]
                if len(partes) >= 2 and "@" not in partes[-1]:
                    rol = partes[-1]
                    linea = separador.join(partes[:-1])
                break

        direccion = Address.parse(linea)
        correo = (direccion.email or "").strip().lower()
        if "@" not in correo or "." not in correo.split("@")[-1]:
            rechazadas.append(linea_bruta.strip())
            continue

        fila = existentes.get(correo)
        if fila is None:
            fila = Mailbox(
                email=correo,
                display_name=direccion.display_name or "",
                role=rol or "empleado",
            )
            scope.add(fila)
            existentes[correo] = fila
            creadas += 1
        else:
            if direccion.display_name:
                fila.display_name = direccion.display_name
            if rol:
                fila.role = rol
            actualizadas += 1

    _auditar(
        scope,
        "casilla:importar",
        scope.tenant_id,
        {"creadas": creadas, "actualizadas": actualizadas, "rechazadas": len(rechazadas)},
        actor=usuario.email,
    )
    scope.session.commit()

    dominios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    metricas = _metricas_por_casilla(scope)
    return MailboxImportOut(
        created=creadas,
        updated=actualizadas,
        rejected=rechazadas,
        mailboxes=[
            _mailbox_out(row, dominios, metricas)
            for row in scope.all(scope.select(Mailbox).order_by(Mailbox.email))
        ],
    )


# --------------------------------------------------------------------------- #
# Cuentas del panel
# --------------------------------------------------------------------------- #


def _validar_casilla_vinculada(scope: TenantScope, payload: UserIn) -> int | None:
    """Resuelve la casilla vinculada de la cuenta.

    Si vino explicita, tiene que pertenecer al tenant (``scope.get`` devuelve
    None para una ajena, igual que para una inexistente). Si no vino, se sugiere
    por coincidencia de direccion: en una PyME la cuenta del panel y la casilla
    vigilada suelen ser la misma persona.
    """
    if payload.mailbox_id is not None:
        casilla = scope.get(Mailbox, payload.mailbox_id)
        if casilla is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="La casilla vinculada no existe.",
            )
        return casilla.id
    coincidente = scope.first(scope.select(Mailbox).where(Mailbox.email == payload.email))
    return coincidente.id if coincidente is not None else None


def _exigir_propietario_para_propietarios(usuario: User, *roles_en_juego: str) -> None:
    """Tocar el rol propietario -asignarlo o quitarlo- es cosa de propietarios."""
    if "propietario" in roles_en_juego and usuario.role != "propietario":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo un propietario puede asignar o modificar cuentas propietarias.",
        )


@router.get("/users", response_model=list[UserOut])
def list_users(
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> list[UserOut]:
    return [user_out(row) for row in scope.all(scope.select(User).order_by(User.created_at))]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> UserOut:
    """Agrega una cuenta con acceso al panel.

    La cuenta nace **sin contrasena**: no puede entrar hasta que acepte una
    invitacion (POST /users/{id}/invitacion genera el link). Como el prototipo
    no envia correo, el link lo copia y comparte quien administra.
    """
    _exigir_propietario_para_propietarios(usuario, payload.role)
    if scope.first(scope.select(User).where(User.email == payload.email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una cuenta con la direccion {payload.email}.",
        )

    fila = User(
        email=payload.email,
        full_name=payload.full_name.strip(),
        role=payload.role,
        status=payload.status,
        invited_by=usuario.email,
        mailbox_id=_validar_casilla_vinculada(scope, payload),
    )
    scope.add(fila)
    _auditar(scope, "cuenta:alta", payload.email, {"rol": payload.role}, actor=usuario.email)
    scope.session.commit()
    return user_out(fila)


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> UserOut:
    fila = scope.get(User, user_id)
    if fila is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cuenta no encontrada.")

    _exigir_propietario_para_propietarios(usuario, fila.role, payload.role)

    duplicada = scope.first(
        scope.select(User).where(User.email == payload.email, User.id != user_id)
    )
    if duplicada is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe otra cuenta con la direccion {payload.email}.",
        )

    # Una empresa sin propietario activo queda sin nadie que pueda administrarla.
    if fila.role == "propietario" and payload.role != "propietario":
        otros = [
            row
            for row in scope.all(scope.select(User).where(User.role == "propietario"))
            if row.id != user_id
        ]
        if not otros:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Tiene que quedar al menos un propietario. Asignale ese rol a otra "
                    "cuenta antes de cambiar esta."
                ),
            )

    fila.email = payload.email
    fila.full_name = payload.full_name.strip()
    fila.role = payload.role
    fila.status = payload.status
    fila.mailbox_id = _validar_casilla_vinculada(scope, payload)

    # Suspender no es solo un estado: mata las sesiones vivas en el acto. Una
    # cuenta suspendida con una pestana abierta no debe seguir viendo la bandeja.
    if fila.status == "suspendido":
        ahora = datetime.now()
        for sesion in scope.all(
            scope.select(AuthSession).where(
                AuthSession.user_id == fila.id, AuthSession.revoked_at.is_(None)
            )
        ):
            sesion.revoked_at = ahora

    _auditar(
        scope,
        "cuenta:actualizar",
        fila.email,
        {"rol": fila.role, "estado": fila.status},
        actor=usuario.email,
    )
    scope.session.commit()
    return user_out(fila)


@router.post(
    "/users/{user_id}/invitacion",
    response_model=InvitacionCreadaOut,
    status_code=status.HTTP_201_CREATED,
)
def crear_invitacion(
    user_id: int,
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> InvitacionCreadaOut:
    """Genera el link de invitacion de una cuenta. Se muestra una sola vez.

    Tambien sirve como reseteo de acceso de una cuenta existente: regenerar el
    link pisa el anterior, y aceptarlo fija una contrasena nueva. El correo no
    viaja: el prototipo no envia mails, el link se copia y se comparte a mano.
    """
    fila = scope.get(User, user_id)
    if fila is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cuenta no encontrada.")
    _exigir_propietario_para_propietarios(usuario, fila.role)
    if fila.status == "suspendido":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cuenta esta suspendida: reactivarla antes de invitar.",
        )

    token, token_hash = generar_token()
    fila.invite_token_hash = token_hash
    fila.invite_expires_at = datetime.now() + timedelta(hours=settings.invite_ttl_hours)
    if fila.password_hash is None:
        fila.status = "invitado"

    _auditar(
        scope,
        "cuenta:invitar",
        fila.email,
        {"vence": fila.invite_expires_at.isoformat()},
        actor=usuario.email,
    )
    scope.session.commit()

    return InvitacionCreadaOut(
        link=f"{settings.frontend_url.rstrip('/')}/invitacion/{token}",
        vence=fila.invite_expires_at,
    )


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("propietario")),
) -> dict:
    fila = scope.get(User, user_id)
    if fila is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cuenta no encontrada.")

    if fila.role == "propietario":
        otros = [
            row
            for row in scope.all(scope.select(User).where(User.role == "propietario"))
            if row.id != user_id
        ]
        if not otros:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No se puede eliminar la unica cuenta propietaria de la empresa.",
            )

    email = fila.email
    scope.session.delete(fila)
    _auditar(scope, "cuenta:baja", email, {}, actor=usuario.email)
    scope.session.commit()
    return {"deleted": email}


# --------------------------------------------------------------------------- #
# Contexto: contrapartes
# --------------------------------------------------------------------------- #


def _observadas(scope: TenantScope) -> dict[str, int]:
    """Correos observados por dominio de remitente, desde los perfiles."""
    conteo: dict[str, int] = {}
    for row in scope.all(scope.select(SenderProfileRow)):
        dominio = Address(email=row.sender_email).registrable_domain
        if dominio:
            conteo[dominio] = conteo.get(dominio, 0) + row.message_count
    return conteo


@router.get("/counterparties", response_model=list[CounterpartyOut])
def list_counterparties(
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> list[CounterpartyOut]:
    observadas = _observadas(scope)
    return [
        CounterpartyOut(
            id=row.id,
            name=row.name,
            domain=row.domain,
            email=row.email,
            contact_name=row.contact_name,
            kind=row.kind,
            handles_payments=row.handles_payments,
            notes=row.notes,
            origin=row.origin,
            created_at=row.created_at,
            observed_messages=observadas.get(
                row.domain or Address(email=row.email).registrable_domain or "", 0
            ),
        )
        for row in scope.all(scope.select(Counterparty).order_by(Counterparty.name))
    ]


def _guardar_contraparte(
    scope: TenantScope, payload: CounterpartyIn, fila: Counterparty | None
) -> Counterparty:
    dominio = payload.domain.strip().lower()
    correo = payload.email.strip().lower()
    if not dominio and correo:
        dominio = Address(email=correo).registrable_domain or ""
    else:
        dominio = (_normalizar_dominios([dominio]) or [""])[0]

    if not dominio:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"No se pudo deducir un dominio de '{payload.domain or payload.email}'. "
                "El dominio es lo que la capa 3 usa como referencia."
            ),
        )

    propios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    if dominio in propios:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"'{dominio}' es un dominio propio de la empresa, no una contraparte. "
                "Los dominios propios se administran en Datos de la empresa."
            ),
        )

    if fila is None:
        fila = Counterparty()
        scope.add(fila)

    fila.name = payload.name.strip()
    fila.domain = dominio
    fila.email = correo
    fila.contact_name = payload.contact_name.strip()
    fila.kind = payload.kind
    fila.handles_payments = payload.handles_payments
    fila.notes = payload.notes.strip()
    return fila


@router.get("/counterparties/suggestions", response_model=list[CounterpartySuggestion])
def suggest_counterparties(
    scope: TenantScope = Depends(get_scope),
    limit: int = Query(default=20, ge=1, le=100),
    usuario: User = Depends(requiere_rol("administrador")),
) -> list[CounterpartySuggestion]:
    """Dominios externos que ya le escriben a la empresa y no estan declarados.

    Es lo que convierte el paso de contexto de una tarea de carga en una de
    revision. Se ordena por volumen porque el que mas escribe es el que mas
    conviene declarar: un homografo suyo es el que mas plausible resulta.
    """
    propios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    declarados = {row.domain for row in scope.all(scope.select(Counterparty)) if row.domain}

    agrupado: dict[str, dict] = {}
    for row in scope.all(scope.select(SenderProfileRow)):
        dominio = Address(email=row.sender_email).registrable_domain
        if not dominio or dominio in propios or dominio in declarados:
            continue
        dato = agrupado.setdefault(
            dominio,
            {
                "messages": 0,
                "email": row.sender_email,
                "name": "",
                "first_seen": row.first_seen,
                "last_seen": row.last_seen,
                "senders": 0,
            },
        )
        dato["messages"] += row.message_count
        dato["senders"] += 1
        if row.message_count and not dato["name"]:
            nombres = list(row.display_names or ())
            dato["name"] = nombres[0] if nombres else ""
        if row.first_seen < dato["first_seen"]:
            dato["first_seen"] = row.first_seen
        if row.last_seen > dato["last_seen"]:
            dato["last_seen"] = row.last_seen

    ordenado = sorted(agrupado.items(), key=lambda par: par[1]["messages"], reverse=True)
    return [
        CounterpartySuggestion(
            name=dato["name"] or dominio,
            domain=dominio,
            email=dato["email"],
            messages=dato["messages"],
            mailboxes=dato["senders"],
            first_seen=dato["first_seen"],
            last_seen=dato["last_seen"],
        )
        for dominio, dato in ordenado[:limit]
    ]


@router.post("/counterparties", response_model=CounterpartyOut, status_code=status.HTTP_201_CREATED)
def create_counterparty(
    payload: CounterpartyIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> CounterpartyOut:
    fila = _guardar_contraparte(scope, payload, None)
    fila.origin = "declarada"

    duplicada = scope.first(
        scope.select(Counterparty).where(
            Counterparty.domain == fila.domain, Counterparty.email == fila.email
        )
    )
    if duplicada is not None and duplicada is not fila:
        scope.session.expunge(fila)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"'{fila.domain}' ya esta declarado como contraparte.",
        )

    _auditar(scope, "contraparte:alta", fila.domain, {"tipo": fila.kind}, actor=usuario.email)
    scope.session.commit()
    return CounterpartyOut(
        id=fila.id,
        name=fila.name,
        domain=fila.domain,
        email=fila.email,
        contact_name=fila.contact_name,
        kind=fila.kind,
        handles_payments=fila.handles_payments,
        notes=fila.notes,
        origin=fila.origin,
        created_at=fila.created_at,
        observed_messages=_observadas(scope).get(fila.domain, 0),
    )


@router.put("/counterparties/{counterparty_id}", response_model=CounterpartyOut)
def update_counterparty(
    counterparty_id: int,
    payload: CounterpartyIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> CounterpartyOut:
    fila = scope.get(Counterparty, counterparty_id)
    if fila is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Contraparte no encontrada."
        )
    _guardar_contraparte(scope, payload, fila)
    _auditar(scope, "contraparte:actualizar", fila.domain, {"tipo": fila.kind}, actor=usuario.email)
    scope.session.commit()
    return CounterpartyOut(
        id=fila.id,
        name=fila.name,
        domain=fila.domain,
        email=fila.email,
        contact_name=fila.contact_name,
        kind=fila.kind,
        handles_payments=fila.handles_payments,
        notes=fila.notes,
        origin=fila.origin,
        created_at=fila.created_at,
        observed_messages=_observadas(scope).get(fila.domain, 0),
    )


@router.delete("/counterparties/{counterparty_id}")
def delete_counterparty(
    counterparty_id: int,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> dict:
    fila = scope.get(Counterparty, counterparty_id)
    if fila is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Contraparte no encontrada."
        )
    dominio = fila.domain
    scope.session.delete(fila)
    _auditar(scope, "contraparte:baja", dominio, {}, actor=usuario.email)
    scope.session.commit()
    return {"deleted": dominio}


@router.post("/counterparties/import", response_model=list[CounterpartyOut])
def import_counterparties(
    payload: CounterpartyImportIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> list[CounterpartyOut]:
    """Alta masiva de contrapartes: una por linea, ``Nombre, dominio`` o solo el dominio."""
    propios = {d.lower() for d in (scope.tenant.domains or ()) if d}
    existentes = {row.domain for row in scope.all(scope.select(Counterparty)) if row.domain}
    creadas = 0

    for linea_bruta in payload.text.splitlines():
        linea = linea_bruta.strip()
        if not linea or linea.startswith("#"):
            continue

        nombre = ""
        resto = linea
        for separador in (",", ";", "\t"):
            if separador in linea:
                partes = [p.strip() for p in linea.split(separador) if p.strip()]
                if len(partes) >= 2:
                    nombre, resto = partes[0], partes[1]
                break

        dominio = (
            Address(email=resto).registrable_domain
            if "@" in resto
            else (_normalizar_dominios([resto]) or [""])[0]
        )
        if not dominio or dominio in propios or dominio in existentes:
            continue

        scope.add(
            Counterparty(
                name=nombre or dominio,
                domain=dominio,
                email=resto.strip().lower() if "@" in resto else "",
                kind=payload.default_kind,
                origin="declarada",
            )
        )
        existentes.add(dominio)
        creadas += 1

    _auditar(
        scope, "contraparte:importar", scope.tenant_id, {"creadas": creadas}, actor=usuario.email
    )
    scope.session.commit()
    return list_counterparties(scope, usuario)


# El endpoint que declara la casilla del conector se mudo a
# ``routes_connectors.py``, junto con la autorizacion y la sincronizacion, y de
# paso dejo de llevar la direccion de correo en la query string.
