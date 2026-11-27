"""Interfaz de linea de comandos.

Existe por una razon concreta: es la **red de seguridad de la demo**. Si el
frontend no compila diez minutos antes de la exposicion, ``make demo`` recorre
los mismos escenarios sobre el mismo motor y muestra el veredicto con la
evidencia de cada capa en la terminal. La logica que ejercita es identica a la
que sirve la API, asi que no es una demo distinta: es la misma sin navegador.
"""

from __future__ import annotations

import argparse
import sys
import textwrap

from antiphishing.config import RiskLevel, get_settings
from antiphishing.db import create_all, session_scope
from antiphishing.models_db import Message, Tenant
from antiphishing.pipeline import AnalysisPipeline, normalized_from_raw_text
from antiphishing.tenancy import TenantScope

# Colores ANSI. Se desactivan solos si la salida no es una terminal.
_COLORS = {
    RiskLevel.CLEAN: "\033[32m",
    RiskLevel.SUSPICIOUS: "\033[33m",
    RiskLevel.RISKY: "\033[38;5;208m",
    RiskLevel.CRITICAL: "\033[31m",
}
_BOLD = "\033[1m"
_DIM = "\033[2m"
_RESET = "\033[0m"


def _supports_color() -> bool:
    return sys.stdout.isatty()


def _paint(text: str, code: str) -> str:
    return f"{code}{text}{_RESET}" if _supports_color() else text


def _level_badge(level: str) -> str:
    return _paint(f" {level.upper():^10} ", _COLORS.get(level, ""))


def _bar(value: float, width: int = 22) -> str:
    filled = int(round(value * width))
    return "█" * filled + "·" * (width - filled)


def _tenant_ids(session) -> list[str]:
    from sqlalchemy import select

    return list(session.execute(select(Tenant.id).order_by(Tenant.id)).scalars().all())


def cmd_demo(args: argparse.Namespace) -> int:
    """Recorre los escenarios sembrados y muestra el veredicto de cada uno."""
    create_all()
    with session_scope() as session:
        tenant_ids = [args.tenant] if args.tenant else _tenant_ids(session)
        if not tenant_ids:
            print("No hay tenants. Correr: make seed")
            return 1

        for tenant_id in tenant_ids:
            scope = TenantScope(session, tenant_id)
            tenant = scope.tenant
            pipeline = AnalysisPipeline(scope)

            print()
            print(_paint("═" * 78, _DIM))
            print(_paint(f" {tenant.name}  ({tenant_id})", _BOLD))
            print(
                _paint(
                    f" respaldo semantico: {pipeline.engine.semantic_backend}"
                    f" | capas activas: {list(pipeline.engine.enabled_layers)}",
                    _DIM,
                )
            )
            print(_paint("═" * 78, _DIM))

            rows = scope.all(
                scope.select(Message)
                .where(Message.scenario.isnot(None))
                .order_by(Message.received_at.desc())
            )
            if not rows:
                print("  (sin escenarios sembrados)")
                continue

            aciertos = 0
            for row in rows:
                verdict = pipeline.evaluate_row(row)
                es_alerta = verdict.level != RiskLevel.CLEAN
                acierto = es_alerta == (row.ground_truth == "phishing")
                aciertos += acierto

                print()
                marca = "" if acierto else _paint("  [DISCREPANCIA]", _COLORS[RiskLevel.CRITICAL])
                print(
                    f"{_level_badge(verdict.level)} {_paint(f'{verdict.risk:5.1f}', _BOLD)}  "
                    f"{row.scenario}{marca}"
                )
                print(_paint(f"  de: {row.sender_display} <{row.sender_email}>", _DIM))
                print(_paint(f"  para: {row.mailbox}  |  {row.subject}", _DIM))

                if args.verbose:
                    for layer in verdict.layers:
                        if layer.confidence <= 0:
                            print(
                                _paint(
                                    f"    capa {layer.layer} · {_bar(0)} sin datos — {layer.note}",
                                    _DIM,
                                )
                            )
                            continue
                        print(
                            f"    capa {layer.layer} · {_bar(layer.score)} "
                            f"{layer.score:4.2f} (conf {layer.confidence:4.2f}) "
                            f"{layer.name}"
                        )
                        for signal in layer.top_signals(2):
                            print(
                                _paint(
                                    textwrap.fill(
                                        f"        · {signal.evidence}",
                                        width=76,
                                        subsequent_indent=" " * 10,
                                    ),
                                    _DIM,
                                )
                            )
                    for boost in verdict.boosts:
                        print(
                            _paint(
                                textwrap.fill(
                                    f"    + refuerzo {boost.code} (+{boost.amount:.2f}): "
                                    f"{boost.evidence}",
                                    width=76,
                                    subsequent_indent=" " * 6,
                                ),
                                _COLORS[RiskLevel.RISKY],
                            )
                        )

                print(
                    textwrap.fill(
                        f"  → {verdict.explanation}",
                        width=76,
                        subsequent_indent="    ",
                    )
                )
                for action in verdict.recommended_actions:
                    print(_paint(f"     ▸ {action}", _COLORS[RiskLevel.SUSPICIOUS]))

            print()
            print(_paint("─" * 78, _DIM))
            print(f"  aciertos: {aciertos}/{len(rows)}")

    print()
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    """Evalua un correo pasado por linea de comandos o por entrada estandar."""
    create_all()
    body = args.body
    if body == "-" or body is None:
        body = sys.stdin.read()

    with session_scope() as session:
        tenant_id = args.tenant or (_tenant_ids(session) or [None])[0]
        if tenant_id is None:
            print("No hay tenants. Correr: make seed")
            return 1

        scope = TenantScope(session, tenant_id)
        pipeline = AnalysisPipeline(scope)

        from antiphishing.models_db import Mailbox

        mailbox = args.mailbox
        if not mailbox:
            first = scope.first(scope.select(Mailbox).order_by(Mailbox.email))
            mailbox = first.email if first else "casilla@ejemplo.com"

        email = normalized_from_raw_text(
            tenant_id=tenant_id,
            mailbox=mailbox,
            sender=args.sender,
            subject=args.subject,
            body=body,
        )
        verdict = pipeline.evaluate_email(email)
        anonymization = pipeline.anonymizer.anonymize(email.text_for_model)

        print()
        print(f"{_level_badge(verdict.level)}  riesgo {verdict.risk:.1f}/100")
        print()
        for layer in verdict.layers:
            if layer.confidence <= 0:
                print(_paint(f"  capa {layer.layer} · sin datos — {layer.note}", _DIM))
                continue
            print(
                f"  capa {layer.layer} · {_bar(layer.score)} {layer.score:4.2f} "
                f"(conf {layer.confidence:4.2f}) {layer.name}"
            )
            for signal in layer.signals:
                print(
                    _paint(
                        textwrap.fill(
                            f"      · {signal.evidence}",
                            width=76,
                            subsequent_indent=" " * 8,
                        ),
                        _DIM,
                    )
                )
        print()
        print(textwrap.fill(f"→ {verdict.explanation}", width=78))
        for action in verdict.recommended_actions:
            print(_paint(f"   ▸ {action}", _COLORS[RiskLevel.SUSPICIOUS]))

        if anonymization.has_pii:
            print()
            print(_paint("  PII detectada y enmascarada antes de la inferencia:", _DIM))
            print(_paint(f"  {dict(anonymization.counts)}", _DIM))
    print()
    return 0


def cmd_info(_args: argparse.Namespace) -> int:
    """Muestra el estado del sistema: tenants, correos, respaldo semantico."""
    from antiphishing.ml.infer import get_classifier

    create_all()
    settings = get_settings()
    print()
    print(_paint(" Estado de la plataforma", _BOLD))
    print(f"  base de datos       {settings.database_url}")
    print(f"  respaldo semantico  {get_classifier().backend_name}")
    print(f"  pesos por capa      {settings.layer_weights}")
    print(
        f"  umbrales            sospechoso={settings.threshold_suspicious} "
        f"riesgoso={settings.threshold_risky} critico={settings.threshold_critical}"
    )

    with session_scope() as session:
        for tenant_id in _tenant_ids(session):
            scope = TenantScope(session, tenant_id)
            tenant = scope.tenant
            total = scope.count(Message)
            visibles = len(scope.all(scope.select(Message).where(Message.is_history.is_(False))))
            print()
            print(_paint(f"  {tenant.name} ({tenant_id})", _BOLD))
            print(f"    dominios      {', '.join(tenant.domains or ())}")
            print(f"    horario       {tenant.business_hours_start}–{tenant.business_hours_end} h")
            print(f"    correos       {total} ({visibles} visibles en bandeja)")
    print()
    return 0


def cmd_purgar(args: argparse.Namespace) -> int:
    """Aplica la politica de conservacion de cada tenant (o la simula)."""
    from antiphishing.db import create_all, migrate_to_head, session_scope
    from antiphishing.retencion import purgar_correos_vencidos, purgar_todos_los_tenants
    from antiphishing.tenancy import TenantScope

    create_all()
    migrate_to_head()

    with session_scope() as session:
        if args.tenant:
            scope = TenantScope(session, args.tenant)
            resultado = {args.tenant: purgar_correos_vencidos(scope, dry_run=args.dry_run)}
        else:
            resultado = purgar_todos_los_tenants(session, dry_run=args.dry_run)

    verbo = "por borrar" if args.dry_run else "borrados"
    if not resultado:
        print("Sin correos vencidos: la politica de conservacion esta al dia.")
        return 0
    for tenant_id, cantidad in resultado.items():
        print(f"{tenant_id}: {cantidad} correo(s) {verbo}")
    return 0


def cmd_reporte_valor(args: argparse.Namespace) -> int:
    """Imprime el reporte de valor de un tenant (RF-15)."""
    from datetime import datetime as _dt

    from antiphishing.reporte_valor import como_markdown, generar_reporte

    create_all()
    with session_scope() as session:
        tenant = session.get(Tenant, args.tenant)
        if tenant is None:
            print(f"No existe el tenant {args.tenant}.", file=sys.stderr)
            return 1
        scope = TenantScope(session, args.tenant)
        hasta = _dt.fromisoformat(args.hasta) if args.hasta else None
        reporte = generar_reporte(scope, dias=args.dias, ticket_medio=args.ticket, hasta=hasta)
        print(como_markdown(reporte, tenant.name))
    return 0


def cmd_exportar_feedback(args: argparse.Namespace) -> int:
    """Exporta el corpus de reentrenamiento etiquetado por los usuarios (RF-11)."""
    from pathlib import Path

    from antiphishing.retroalimentacion import exportar_corpus

    create_all()
    with session_scope() as session:
        scope = TenantScope(session, args.tenant)
        destino = Path(args.salida or f"data/feedback/{args.tenant}.jsonl")
        n = exportar_corpus(scope, destino)
    print(f"{n} ejemplo(s) etiquetado(s) -> {destino} (solo texto anonimizado)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="antiphishing",
        description="Plataforma antiphishing con IA multicapa — PFI Pedaccio/Prados, UADE",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="Recorre los escenarios sembrados")
    demo.add_argument("--tenant", help="Un tenant en particular")
    demo.add_argument("-v", "--verbose", action="store_true", help="Muestra el detalle por capa")
    demo.set_defaults(func=cmd_demo)

    analyze = sub.add_parser("analyze", help="Evalua un correo suelto")
    analyze.add_argument("--sender", required=True, help="'Nombre <mail@dominio>'")
    analyze.add_argument("--subject", default="", help="Asunto")
    analyze.add_argument("--body", default="-", help="Cuerpo, o '-' para leer de stdin")
    analyze.add_argument("--mailbox", default="", help="Casilla del tenant que recibe")
    analyze.add_argument("--tenant", help="Tenant")
    analyze.set_defaults(func=cmd_analyze)

    info = sub.add_parser("info", help="Estado del sistema")
    info.set_defaults(func=cmd_info)

    purgar = sub.add_parser(
        "purgar", help="Borra los correos vencidos segun la politica de conservacion"
    )
    purgar.add_argument("--tenant", help="Un tenant en particular (por defecto, todos)")
    purgar.add_argument("--dry-run", action="store_true", help="Cuenta lo que borraria, sin borrar")
    purgar.set_defaults(func=cmd_purgar)

    valor = sub.add_parser("reporte-valor", help="Reporte periodico de valor (RF-15)")
    valor.add_argument("--tenant", required=True)
    valor.add_argument("--dias", type=int, default=30)
    valor.add_argument("--ticket", type=float, default=0.0, help="Ticket medio de pago, USD")
    valor.add_argument("--hasta", help="Fecha de cierre ISO (por defecto, hoy)")
    valor.set_defaults(func=cmd_reporte_valor)

    exportar = sub.add_parser(
        "exportar-feedback", help="Corpus de reentrenamiento desde el feedback (RF-11)"
    )
    exportar.add_argument("--tenant", required=True)
    exportar.add_argument("--salida", help="Ruta JSONL (por defecto data/feedback/<tenant>.jsonl)")
    exportar.set_defaults(func=cmd_exportar_feedback)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
