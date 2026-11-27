"""Panel de administracion: metricas, tenants, conectores, umbrales y auditoria.

Cubre lo que la Seccion 3.3 del informe pide del panel: amenazas detectadas por
tipo y por periodo, casillas mas atacadas, estado de los conectores, gestion de
umbrales y registro de auditoria.
"""

from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select

from antiphishing.api.deps import get_config, get_pipeline, get_scope, requiere_rol
from antiphishing.api.schemas import (
    ConnectorOut,
    DailyPoint,
    DashboardOut,
    LayerActivity,
    LevelCount,
    MailboxRisk,
    TenantOut,
    ThresholdsIn,
    ThresholdsOut,
)
from antiphishing.config import RiskLevel, Settings
from antiphishing.db import get_db
from antiphishing.engine.contracts import LAYER_NAMES
from antiphishing.models_db import (
    AuditLog,
    ConnectorState,
    Mailbox,
    Message,
    Tenant,
    User,
)
from antiphishing.pipeline import AnalysisPipeline
from antiphishing.tenancy import TenantScope

router = APIRouter(tags=["administracion"])


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(
    session=Depends(get_db),
    settings=Depends(get_config),
) -> list[TenantOut]:
    """Tenants disponibles, para el conmutador de la demo.

    Solo existe en **modo demo** (``AP_DEMO_MODE``): lista los clientes de la
    plataforma, y con autenticacion activa nadie tiene por que ver esa lista.
    Fuera del modo demo responde 404, como si la ruta no existiera.
    """
    if not settings.demo_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No encontrado.")
    tenants = session.execute(select(Tenant).order_by(Tenant.name)).scalars().all()

    # Una sola consulta agregada en lugar de una por tenant. La version anterior
    # traia todas las casillas de cada cliente a memoria para contarlas, y este
    # endpoint lo llama el conmutador de la interfaz en cada carga.
    counts = dict(
        session.execute(
            select(Mailbox.tenant_id, func.count(Mailbox.id)).group_by(Mailbox.tenant_id)
        ).all()
    )

    result: list[TenantOut] = []
    for tenant in tenants:
        count = int(counts.get(tenant.id, 0))
        result.append(
            TenantOut(
                id=tenant.id,
                name=tenant.name,
                domains=list(tenant.domains or ()),
                plan=tenant.plan,
                mailboxes=count,
                business_hours=[tenant.business_hours_start, tenant.business_hours_end],
            )
        )
    return result


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(
    scope: TenantScope = Depends(get_scope),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
) -> DashboardOut:
    """Vision agregada de las amenazas detectadas para este tenant."""
    if pipeline.score_pending():
        scope.session.commit()

    tenant = scope.tenant
    visible = scope.all(scope.select(Message).where(Message.is_history.is_(False)))
    history_count = len(scope.all(scope.select(Message).where(Message.is_history.is_(True))))

    by_level: dict[str, int] = defaultdict(int)
    layer_triggered: dict[int, int] = defaultdict(int)
    layer_scores: dict[int, list[float]] = defaultdict(list)
    mailbox_stats: dict[str, dict] = {}
    daily: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "alerts": 0})
    scenario_hits: dict[str, dict] = {}
    pii_totals: dict[str, int] = defaultdict(int)
    latencies: list[float] = []
    scored = 0
    alerts = 0

    for row in visible:
        for marker, count in (row.pii_counts or {}).items():
            pii_totals[marker] += int(count or 0)

        day_key = row.received_at.date().isoformat()
        daily[day_key]["total"] += 1

        stats = mailbox_stats.setdefault(row.mailbox, {"total": 0, "alerts": 0, "max_risk": 0.0})
        stats["total"] += 1

        verdict = row.verdict
        if verdict is None:
            continue

        scored += 1
        by_level[verdict.level] += 1
        latencies.append(verdict.total_latency_ms or 0.0)
        stats["max_risk"] = max(stats["max_risk"], verdict.risk)

        is_alert = verdict.level != RiskLevel.CLEAN
        if is_alert:
            alerts += 1
            stats["alerts"] += 1
            daily[day_key]["alerts"] += 1

        for layer in verdict.triggered_layers or ():
            layer_triggered[int(layer)] += 1
        for layer in verdict.layers or ():
            layer_scores[int(layer["layer"])].append(float(layer.get("score") or 0.0))

        if row.scenario:
            scenario_hits[row.scenario] = {
                "escenario": row.scenario,
                "verdad": row.ground_truth,
                "riesgo": verdict.risk,
                "nivel": verdict.level,
                "acierto": (verdict.level != RiskLevel.CLEAN) == (row.ground_truth == "phishing"),
            }

    display_names = {row.email: row.display_name for row in scope.all(scope.select(Mailbox))}

    top_mailboxes = sorted(
        (
            MailboxRisk(
                mailbox=email,
                display_name=display_names.get(email, ""),
                total=data["total"],
                alerts=data["alerts"],
                max_risk=round(data["max_risk"], 2),
            )
            for email, data in mailbox_stats.items()
        ),
        key=lambda m: (m.alerts, m.max_risk),
        reverse=True,
    )[:8]

    return DashboardOut(
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        total_messages=len(visible),
        history_messages=history_count,
        scored_messages=scored,
        alerts=alerts,
        by_level=[
            LevelCount(level=level, count=by_level.get(level, 0)) for level in RiskLevel.ORDER
        ],
        layer_activity=[
            LayerActivity(
                layer=number,
                name=LAYER_NAMES[number],
                triggered=layer_triggered.get(number, 0),
                mean_score=round(sum(layer_scores.get(number, ())) / len(layer_scores[number]), 4)
                if layer_scores.get(number)
                else 0.0,
            )
            for number in sorted(LAYER_NAMES)
        ],
        top_mailboxes=top_mailboxes,
        daily=[
            DailyPoint(day=day, total=data["total"], alerts=data["alerts"])
            for day, data in sorted(daily.items())
        ],
        top_scenarios=sorted(scenario_hits.values(), key=lambda s: s["riesgo"], reverse=True),
        semantic_backend=pipeline.engine.semantic_backend,
        mean_latency_ms=round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        pii_markers_total=dict(sorted(pii_totals.items())),
    )


@router.get("/connectors", response_model=list[ConnectorOut])
def list_connectors(
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> list[ConnectorOut]:
    """Estado de los conectores de correo del tenant. Pantalla de configuracion."""
    rows = {row.provider: row for row in scope.all(scope.select(ConnectorState))}

    result: list[ConnectorOut] = []
    for provider in ("synthetic", "gmail", "outlook"):
        row = rows.get(provider)
        if row is None:
            # El conector sintetico se reporta como activo si hay correos suyos.
            has_data = provider == "synthetic" and bool(
                scope.all(scope.select(Message).where(Message.source == "synthetic").limit(1))
            )
            result.append(
                ConnectorOut(
                    provider=provider,
                    status="activo" if has_data else "desconectado",
                    writes_labels=False,
                )
            )
            continue
        result.append(
            ConnectorOut(
                provider=row.provider,
                status=row.status,
                account=row.account,
                last_sync_at=row.last_sync_at,
                messages_ingested=row.messages_ingested,
                last_error=row.last_error,
                writes_labels=(provider == "gmail" and settings.gmail_enable_labels),
            )
        )
    return result


@router.get("/settings/thresholds", response_model=ThresholdsOut)
def get_thresholds(
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    usuario: User = Depends(requiere_rol("administrador")),
) -> ThresholdsOut:
    tenant = scope.tenant
    return ThresholdsOut(
        suspicious=tenant.threshold_suspicious
        if tenant.threshold_suspicious is not None
        else settings.threshold_suspicious,
        risky=tenant.threshold_risky
        if tenant.threshold_risky is not None
        else settings.threshold_risky,
        critical=tenant.threshold_critical
        if tenant.threshold_critical is not None
        else settings.threshold_critical,
        weights={f"capa_{number}": weight for number, weight in settings.layer_weights.items()},
    )


@router.put("/settings/thresholds", response_model=ThresholdsOut)
def update_thresholds(
    payload: ThresholdsIn,
    scope: TenantScope = Depends(get_scope),
    settings: Settings = Depends(get_config),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
    usuario: User = Depends(requiere_rol("administrador")),
) -> ThresholdsOut:
    """Actualiza los umbrales del tenant y vuelve a puntuar su bandeja.

    Reevaluar en el acto es lo que hace util la pantalla en la exposicion: se
    mueve el umbral y se ve como cambia la bandeja, que es la forma concreta de
    mostrar el compromiso entre deteccion y falsos positivos.
    """
    tenant = scope.tenant
    tenant.threshold_suspicious = payload.suspicious
    tenant.threshold_risky = payload.risky
    tenant.threshold_critical = payload.critical

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="umbrales:actualizar",
            target=tenant.id,
            detail={
                "sospechoso": payload.suspicious,
                "riesgoso": payload.risky,
                "critico": payload.critical,
            },
        )
    )
    scope.session.flush()

    refreshed = AnalysisPipeline(scope, engine=pipeline.engine)
    rescored = refreshed.score_pending(overwrite=True)
    scope.session.commit()

    return ThresholdsOut(
        suspicious=payload.suspicious,
        risky=payload.risky,
        critical=payload.critical,
        weights={f"capa_{number}": weight for number, weight in settings.layer_weights.items()},
        rescored=rescored,
    )


@router.get("/audit")
def get_audit_log(
    scope: TenantScope = Depends(get_scope),
    limit: int = 50,
    usuario: User = Depends(requiere_rol("administrador")),
) -> list[dict]:
    """Registro de auditoria del tenant (Seccion 3.3)."""
    rows = scope.all(scope.select(AuditLog).order_by(AuditLog.at.desc()).limit(limit))
    return [
        {
            "at": row.at.isoformat(timespec="seconds"),
            "actor": row.actor,
            "action": row.action,
            "target": row.target,
            "detail": dict(row.detail or {}),
        }
        for row in rows
    ]
