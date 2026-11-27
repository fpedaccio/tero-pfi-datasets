"""Motor de base de datos y sesiones.

Se usa SQLite a proposito: la demo tiene que levantarse con un comando y sin
Docker, y el volumen del prototipo (miles de correos, no millones) esta muy
por debajo de lo que SQLite maneja con comodidad. El acceso pasa siempre por
SQLAlchemy, asi que migrar a PostgreSQL para el despliegue multi-tenant real es
cambiar la URL de conexion.

**Convencion de fechas.** Todas las fechas se guardan como ``datetime`` naive en
la hora local del tenant. La alternativa -guardar UTC y convertir- es mas
correcta en general, pero todo el analisis temporal de la capa 4 razona sobre
horario laboral local y el alcance del proyecto es el mercado argentino
(UTC-3, sin horario de verano). Se elige la convencion que elimina una clase
entera de errores de conversion en el codigo que mas importa.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from antiphishing.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _normalize_sqlite_url(url: str) -> str:
    """Resuelve la ruta relativa de SQLite contra la raiz del repositorio."""
    settings = get_settings()
    prefix = "sqlite:///"
    if url.startswith(prefix):
        raw = url[len(prefix) :]
        if not raw.startswith("/"):
            resolved = settings.resolve(raw.lstrip("./"))
            resolved.parent.mkdir(parents=True, exist_ok=True)
            return f"{prefix}{resolved}"
    return url


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = _normalize_sqlite_url(settings.database_url)
        connect_args: dict = {}
        if url.startswith("sqlite"):
            # SQLite admite un solo escritor. Con el timeout por defecto de 5 s,
            # dos peticiones concurrentes que escriban -abrir la bandeja y el
            # panel casi a la vez- hacian que la segunda muriera con
            # "database is locked" y devolviera 500. Treinta segundos alcanzan
            # para cualquier operacion del prototipo.
            connect_args["timeout"] = 30.0
        _engine = create_engine(url, echo=False, future=True, connect_args=connect_args)

        if url.startswith("sqlite"):

            @event.listens_for(_engine, "connect")
            def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover
                cursor = dbapi_connection.cursor()
                # Las claves foraneas no se aplican en SQLite salvo que se pidan.
                cursor.execute("PRAGMA foreign_keys=ON")
                # WAL permite que la API lea mientras el seed escribe.
                cursor.execute("PRAGMA journal_mode=WAL")
                # Espera en lugar de fallar cuando otra conexion tiene la
                # transaccion de escritura.
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.close()

    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    """Sesion transaccional: confirma al salir bien, revierte ante excepcion."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """Dependencia de FastAPI."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def create_all() -> None:
    from antiphishing.models_db import Base

    Base.metadata.create_all(bind=get_engine())


def migrate_to_head() -> None:
    """Aplica las migraciones de esquema pendientes.

    Complementa a ``create_all()``: ese crea tablas que faltan pero **no**
    agrega columnas a tablas existentes (la trampa que documenta el docstring de
    ``TenantProfile``). Las revisiones estan escritas con guardas de idempotencia
    -miran ``PRAGMA table_info`` antes de agregar- porque sobre una base recien
    creada las columnas ya existen via ``create_all()``.
    """
    from alembic import command
    from alembic.config import Config

    from antiphishing.config import REPO_ROOT

    config = Config()
    config.set_main_option(
        "script_location", str(REPO_ROOT / "backend" / "antiphishing" / "migrations")
    )
    command.upgrade(config, "head")


def drop_all() -> None:
    from antiphishing.models_db import Base

    Base.metadata.drop_all(bind=get_engine())


def reset_engine() -> None:
    """Descarta el motor cacheado. Lo usan los tests para apuntar a otra base."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
