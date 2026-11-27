"""Aplicacion FastAPI de la plataforma.

Levanta con:

    make api     # solo la API, en http://localhost:8000/docs
    make dev     # API + frontend

La API es el unico camino por el que el frontend accede a los datos, y todo
endpoint acotado a un tenant pasa por ``TenantScope``. Ver ``api/deps.py`` para
la limitacion conocida sobre la resolucion del tenant en el prototipo.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from antiphishing import __version__
from antiphishing.api import (
    routes_admin,
    routes_auth,
    routes_connectors,
    routes_inbox,
    routes_org,
    routes_valor,
)
from antiphishing.config import get_settings, warn_if_insecure
from antiphishing.db import create_all, migrate_to_head

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)

app = FastAPI(
    title="Tero · plataforma antiphishing con IA multicapa",
    description=(
        "Tero protege el correo corporativo de las PyMEs contra phishing y Business "
        "Email Compromise. Motor de deteccion de cinco capas, anonimizacion de datos "
        "personales previa a toda inferencia y aislamiento logico por cliente. "
        "Prototipo del Proyecto Final de Ingenieria de Pedaccio y Prados (UADE).\n\n"
        "El nombre viene del pajaro: el tero vigila el campo y grita apenas alguien "
        "se acerca, antes de que pase nada."
    ),
    version=__version__,
)

# El frontend de Next.js corre en otro puerto durante el desarrollo.
#
# Se acepta cualquier puerto de loopback y no solo el 3000: Next elige otro
# puerto solo cuando el 3000 esta ocupado, y ahi la interfaz quedaba sin poder
# hablar con la API por un error de CORS que no dice que paso. Sigue acotado a
# localhost y 127.0.0.1, asi que ningun origen remoto entra.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_auth.router, prefix="/api")
app.include_router(routes_inbox.router, prefix="/api")
app.include_router(routes_admin.router, prefix="/api")
app.include_router(routes_org.router, prefix="/api")
app.include_router(routes_connectors.router, prefix="/api")
app.include_router(routes_valor.router, prefix="/api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Arranque y apagado de la aplicacion.

    Se usa ``lifespan`` y no ``@app.on_event("startup")``, que esta obsoleto en
    las versiones actuales de FastAPI y emite una advertencia de deprecacion.
    """
    # create_all() crea las tablas que falten (incluidas las nuevas) pero no
    # agrega columnas a tablas existentes; de eso se ocupan las migraciones.
    create_all()
    migrate_to_head()

    # La politica de conservacion se aplica en cada arranque; el camino para un
    # cron externo es `python -m antiphishing.cli purgar`. Ver retencion.py.
    from antiphishing.db import session_scope
    from antiphishing.retencion import purgar_todos_los_tenants

    with session_scope() as session:
        purgados = purgar_todos_los_tenants(session)
    if purgados:
        logging.getLogger(__name__).info(
            "retencion: %s correos purgados en %s tenant(s)",
            sum(purgados.values()),
            len(purgados),
        )

    settings = get_settings()
    logging.getLogger(__name__).info(
        "base de datos: %s | respaldo semantico configurado: %s",
        settings.database_url,
        settings.semantic_backend,
    )
    # Deja constancia en el log si la configuracion no es apta para datos reales.
    warn_if_insecure(settings)

    # Sincronizacion automatica de Gmail y Outlook, apagada por defecto: ni los
    # tests ni `make api` deben salir a la API de Google o de Microsoft por sorpresa.
    tarea_de_sync = None
    if settings.gmail_sync_interval_minutes > 0:
        import asyncio

        tarea_de_sync = asyncio.create_task(
            routes_connectors.sincronizar_periodicamente(settings.gmail_sync_interval_minutes)
        )
        logging.getLogger(__name__).info(
            "sincronizacion automatica de Gmail y Outlook cada %s minutos",
            settings.gmail_sync_interval_minutes,
        )

    yield

    if tarea_de_sync is not None:
        tarea_de_sync.cancel()


app.router.lifespan_context = lifespan


@app.get("/api/health", tags=["salud"])
def health() -> dict:
    from antiphishing.ml.infer import get_classifier

    return {
        "status": "ok",
        "version": __version__,
        "semantic_backend": get_classifier().backend_name,
        # El frontend decide con esto si muestra el conmutador de empresas de
        # la demo. Es publico a proposito: el modo demo no es un secreto, es
        # una configuracion que warn_if_insecure() ya denuncia en el log.
        "demo_mode": get_settings().demo_mode,
    }
