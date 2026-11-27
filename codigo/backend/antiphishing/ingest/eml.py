"""Ingesta de archivos ``.eml`` sueltos.

Sirve para dos cosas concretas. La primera es probar el motor contra un correo
real sin conectar una casilla: se exporta el mensaje desde el cliente de correo y
se lo pasa por aca. La segunda es incorporar los corpus publicos distribuidos
como archivos individuales -el de Nazario, por ejemplo, que el informe cita en su
Tabla III- sin escribir un cargador aparte para cada uno.

    uv run python -m antiphishing.ingest.eml correo.eml --mailbox pagos@andina.com.ar
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from antiphishing.db import create_all, session_scope
from antiphishing.ingest.base import NormalizedEmail
from antiphishing.models_db import Mailbox, Tenant
from antiphishing.preprocess.mime import normalize_eml_file
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)


class EmlSource:
    """Fuente que lee archivos ``.eml`` de un directorio o de una lista."""

    name = "eml"

    def __init__(self, paths: list[Path], mailbox: str, tenant_id: str) -> None:
        self._paths = paths
        self._mailbox = mailbox
        self.tenant_id = tenant_id

    @classmethod
    def from_directory(cls, directory: Path, mailbox: str, tenant_id: str) -> EmlSource:
        paths = sorted(directory.rglob("*.eml"))
        return cls(paths, mailbox, tenant_id)

    def fetch(
        self,
        tenant_id: str | None = None,
        since: datetime | None = None,
        limit: int | None = None,
    ) -> Iterator[NormalizedEmail]:
        del tenant_id
        emitted = 0
        for path in self._paths:
            if limit is not None and emitted >= limit:
                return
            try:
                email = normalize_eml_file(path, self.tenant_id, self._mailbox)
            except Exception:
                # Un archivo corrupto no debe cortar la ingesta de los demas: en
                # los corpus publicos siempre hay algunos ilegibles.
                logger.exception("no se pudo interpretar %s", path)
                continue
            if since is not None and email.received_at < since:
                continue
            emitted += 1
            yield email


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    parser = argparse.ArgumentParser(description="Ingiere archivos .eml")
    parser.add_argument("ruta", help="Archivo .eml o directorio que los contenga")
    parser.add_argument("--tenant", help="Tenant (por defecto, el primero)")
    parser.add_argument("--mailbox", help="Casilla que los recibe")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--history",
        action="store_true",
        help="Ingiere como historial: alimenta los perfiles pero no se evalua",
    )
    args = parser.parse_args(argv)

    from sqlalchemy import select

    from antiphishing.pipeline import AnalysisPipeline

    create_all()
    ruta = Path(args.ruta)
    if not ruta.exists():
        print(f"No existe: {ruta}", file=sys.stderr)
        return 1

    with session_scope() as session:
        tenant_id = (
            args.tenant or session.execute(select(Tenant.id).order_by(Tenant.id)).scalars().first()
        )
        if tenant_id is None:
            print("No hay tenants cargados. Correr 'make seed'.", file=sys.stderr)
            return 1

        scope = TenantScope(session, tenant_id)
        mailbox = args.mailbox
        if not mailbox:
            first = scope.first(scope.select(Mailbox).order_by(Mailbox.email))
            if first is None:
                print("El tenant no tiene casillas. Indicar --mailbox.", file=sys.stderr)
                return 1
            mailbox = first.email

        source = (
            EmlSource.from_directory(ruta, mailbox, tenant_id)
            if ruta.is_dir()
            else EmlSource([ruta], mailbox, tenant_id)
        )
        emails = list(source.fetch(limit=args.limit))
        if not emails:
            print("No se encontraron archivos .eml interpretables.", file=sys.stderr)
            return 1

        pipeline = AnalysisPipeline(scope)
        stored, scored = pipeline.ingest(emails, is_history=args.history, score=not args.history)

        print(f"\nIngeridos {len(emails)} correo(s) en {tenant_id} → {mailbox}")
        print(f"  nuevos: {stored}  ·  evaluados: {scored}")

        if not args.history:
            from antiphishing.models_db import Message

            for email in emails[:10]:
                row = scope.first(
                    scope.select(Message).where(Message.message_id == email.message_id)
                )
                if row is not None and row.verdict is not None:
                    print(
                        f"  {row.verdict.level:<11} {row.verdict.risk:5.1f}  "
                        f"{(row.subject or '(sin asunto)')[:56]}"
                    )
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
