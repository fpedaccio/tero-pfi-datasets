"""Punto de corte del conector de Microsoft Graph.

Revision: 0004
Anterior: 0003

Gmail guarda su corte en ``history_id``, un numero corto. Graph devuelve un
``@odata.deltaLink``: una URL completa con un token opaco que puede pasar los
mil caracteres. No entra en ``String(64)``, y estirar esa columna mezclaria dos
cosas distintas en un mismo campo, asi que el corte de Graph va en una columna
propia.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _columnas(tabla: str) -> set[str]:
    conn = op.get_bind()
    return {fila[1] for fila in conn.exec_driver_sql(f'PRAGMA table_info("{tabla}")')}


def upgrade() -> None:
    columnas = _columnas("connector_state")
    # Una base nueva ya la tiene: la creo create_all() desde el modelo.
    if columnas and "delta_link" not in columnas:
        op.add_column("connector_state", sa.Column("delta_link", sa.Text(), nullable=True))


def downgrade() -> None:
    if "delta_link" in _columnas("connector_state"):
        op.drop_column("connector_state", "delta_link")
