"""Verifier de PKCE en el estado del flujo OAuth.

Revision: 0002
Anterior: 0001

La libreria de Google activa PKCE por defecto: genera un ``code_verifier`` al
armar la URL de consentimiento y Google exige ese mismo valor al canjear el
codigo. El canje ocurre en **otro request**, con otra instancia del ``Flow``,
asi que el verifier hay que persistirlo junto al ``state``. Sin esta columna el
canje falla con ``invalid_grant: Missing code verifier``, que fue exactamente el
error que aparecio al conectar la primera casilla real.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _columnas(tabla: str) -> set[str]:
    conn = op.get_bind()
    return {fila[1] for fila in conn.exec_driver_sql(f'PRAGMA table_info("{tabla}")')}


def upgrade() -> None:
    columnas = _columnas("oauth_states")
    # Una base nueva ya la tiene: la creo create_all() desde el modelo.
    if columnas and "code_verifier" not in columnas:
        op.add_column("oauth_states", sa.Column("code_verifier", sa.String(128), nullable=True))


def downgrade() -> None:
    if "code_verifier" in _columnas("oauth_states"):
        op.drop_column("oauth_states", "code_verifier")
