"""Entorno de Alembic.

Reusa el motor de ``antiphishing.db`` para que las migraciones corran contra la
misma base (y con los mismos PRAGMA de SQLite) que la aplicacion. Se puede
invocar de dos maneras y las dos terminan aca:

- al arrancar la API (``db.migrate_to_head()`` en el lifespan);
- a mano, con ``alembic upgrade head`` desde la raiz del repositorio.
"""

from __future__ import annotations

import sys
from pathlib import Path

from alembic import context

# Para la invocacion por CLI: hace importable el paquete antiphishing.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from antiphishing.db import get_engine  # noqa: E402
from antiphishing.models_db import Base  # noqa: E402

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    from antiphishing.config import get_settings

    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = get_engine()
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite no altera tablas en el lugar: batch las recrea cuando hace falta.
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
