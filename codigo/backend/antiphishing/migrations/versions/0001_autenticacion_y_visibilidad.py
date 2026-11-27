"""Autenticacion real y niveles de visibilidad de contenido.

Revision: 0001
Anterior: ninguna

Agrega a tablas **existentes** las columnas que ``create_all()`` no puede
agregar: credenciales e invitaciones en ``users``, y la politica de visibilidad
de contenido en ``tenant_profiles``. Las tablas nuevas de esta entrega
(``auth_sessions``) no aparecen aca: las crea ``create_all()``.

Cada operacion esta **guardada por PRAGMA table_info**: sobre una base recien
creada las columnas ya existen (los modelos las declaran y ``create_all()``
corre antes que las migraciones en el lifespan), y sobre una base sembrada
antes de esta entrega, faltan. La guarda hace la revision idempotente en ambos
caminos sin necesidad de ``alembic stamp``.

Nota de SQLite: ``ALTER TABLE ADD COLUMN`` no puede declarar una FK, asi que en
bases previas ``users.mailbox_id`` queda como columna suelta. Las bases nuevas
si llevan la FK (viene de ``create_all()``); la integridad del vinculo la
garantiza igual el endpoint, que valida la casilla contra el tenant.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _columnas(tabla: str) -> set[str]:
    conn = op.get_bind()
    return {fila[1] for fila in conn.exec_driver_sql(f'PRAGMA table_info("{tabla}")')}


def upgrade() -> None:
    usuarios = _columnas("users")
    if usuarios:  # una base vacia no tiene la tabla: create_all() la crea completa
        if "password_hash" not in usuarios:
            op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
        if "invite_token_hash" not in usuarios:
            op.add_column("users", sa.Column("invite_token_hash", sa.String(64), nullable=True))
        if "invite_expires_at" not in usuarios:
            op.add_column("users", sa.Column("invite_expires_at", sa.DateTime(), nullable=True))
        if "mailbox_id" not in usuarios:
            op.add_column("users", sa.Column("mailbox_id", sa.Integer(), nullable=True))

    perfiles = _columnas("tenant_profiles")
    if perfiles and "content_visibility" not in perfiles:
        op.add_column(
            "tenant_profiles",
            sa.Column(
                "content_visibility",
                sa.String(16),
                nullable=False,
                server_default="intermedio",
            ),
        )


def downgrade() -> None:
    # SQLite >= 3.35 sabe DROP COLUMN; alcanza para deshacer en desarrollo.
    usuarios = _columnas("users")
    for columna in ("password_hash", "invite_token_hash", "invite_expires_at", "mailbox_id"):
        if columna in usuarios:
            op.drop_column("users", columna)
    if "content_visibility" in _columnas("tenant_profiles"):
        op.drop_column("tenant_profiles", "content_visibility")
