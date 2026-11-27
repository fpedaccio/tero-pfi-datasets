"""Alcance, vencimiento y revocacion de la retroalimentacion.

Revision: 0003
Anterior: 0002

Cierra un agujero que estaba abierto en produccion. Confirmar un correo como
legitimo apaga las senales de novedad del vinculo (capa 2), y hasta ahora esa
confirmacion se agregaba **por empresa, sin mirar quien la hizo, sin alcance y
sin vencimiento**, ademas de no tener forma de revocarse.

La consecuencia concreta: un atacante que comprometia la casilla de la persona
de menor privilegio se mandaba un correo a si mismo, apretaba "Es legitimo" y
apagaba las senales de novedad de su propio dominio para toda la empresa, al
instante y para siempre.

Las tres columnas que agrega esta revision son lo que lo cierra:

- ``scope``: ``usuario`` por defecto -vale solo dentro de la casilla que la
  escribio- y ``empresa`` cuando la decide quien tiene el rol para decidir por
  terceros.
- ``expires_at``: 180 dias. Una relacion comercial envejece y el dominio de un
  proveedor que cerro lo puede recomprar cualquiera.
- ``revoked_at``: la vuelta atras, que no existia.

**Las filas que ya estaban quedan con ``scope="usuario"``**, que es el valor
seguro: si alguna de ellas fue parte de un abuso, pierde el alcance de empresa
en cuanto se aplica esta migracion. Se prefiere eso a conservar un permiso que
nunca se otorgo de forma explicita. El unico costo es que una confirmacion
legitima hecha por un administrador antes de este cambio hay que volver a
hacerla; es barato y se nota enseguida.

Y quedan **sin vencimiento**: ponerles una fecha retroactiva vencida apagaria
de golpe confianza que la empresa si quiso dar. Vencen las nuevas.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _columnas(tabla: str) -> set[str]:
    conn = op.get_bind()
    return {fila[1] for fila in conn.exec_driver_sql(f'PRAGMA table_info("{tabla}")')}


def upgrade() -> None:
    columnas = _columnas("feedback")
    # Una base nueva ya las tiene: las creo create_all() desde el modelo.
    if not columnas:
        return

    if "scope" not in columnas:
        # `server_default` y no `default`: la de SQLAlchemy solo corre al
        # insertar desde Python, asi que las filas que ya estan se quedarian en
        # NULL y `is_active` las leeria como alcance desconocido.
        op.add_column(
            "feedback",
            sa.Column("scope", sa.String(16), nullable=False, server_default="usuario"),
        )
    if "expires_at" not in columnas:
        op.add_column("feedback", sa.Column("expires_at", sa.DateTime(), nullable=True))
    if "revoked_at" not in columnas:
        op.add_column("feedback", sa.Column("revoked_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    columnas = _columnas("feedback")
    for nombre in ("revoked_at", "expires_at", "scope"):
        if nombre in columnas:
            op.drop_column("feedback", nombre)
