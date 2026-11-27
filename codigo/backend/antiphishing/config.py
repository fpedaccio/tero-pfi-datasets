"""Configuracion central de la plataforma.

Todo parametro calibrable vive aca y se puede sobrescribir por variable de
entorno con el prefijo ``AP_`` o por el archivo ``.env``. Los pesos y umbrales
de la fusion son configurables a proposito: la Seccion 3.2 del informe los
define como "calibrados sobre el conjunto de validacion", y la calibracion
escribe justamente sobre estos valores.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

SemanticBackend = Literal["auto", "beto", "baseline", "lexicon"]

# Clave maestra de desarrollo. Publica a proposito: es la que trae .env.example.
DEFAULT_DEV_MASTER_KEY = "dev-only-master-key-cambiar-en-produccion-por-favor"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="AP_",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Persistencia ---
    database_url: str = "sqlite:///./data/antiphishing.db"

    # --- Privacidad ---
    # Clave maestra de la que se deriva, por HKDF, una clave Fernet distinta
    # para cada tenant. Ver preprocess/pii.py.
    #
    # El valor por defecto es publico -esta en este archivo y en .env.example-, y
    # los identificadores de tenant son adivinables, asi que con la clave por
    # defecto **todas las claves derivadas son calculables**. Sirve para
    # desarrollo y para la demo; en cualquier despliegue con correo real hay que
    # reemplazarla. ``warn_if_insecure()`` lo advierte al arrancar.
    master_key: str = DEFAULT_DEV_MASTER_KEY

    # --- Fusion: pesos por capa ---
    weight_behavior: float = 0.20
    weight_graph: float = 0.22
    weight_homograph: float = 0.24
    weight_temporal: float = 0.10
    weight_semantic: float = 0.24

    # --- Fusion: umbrales de nivel (escala 0-100) ---
    threshold_suspicious: float = 35.0
    threshold_risky: float = 60.0
    threshold_critical: float = 80.0

    # --- Capa 5 ---
    semantic_backend: SemanticBackend = "auto"
    beto_model_dir: Path = Path("models/beto-spaphish")
    baseline_model_path: Path = Path("models/baseline.joblib")
    # Debajo de esta confianza el texto anonimizado se manda a contraste LLM.
    semantic_confidence_floor: float = 0.45
    llm_contrast_enabled: bool = False
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"

    # --- Autenticacion ---
    # Modo demo: sin header Authorization, el tenant se resuelve como en el
    # prototipo original (X-Tenant-Id o el primero) y el usuario efectivo es el
    # primer propietario. Existe para la exposicion de la tesis: el conmutador
    # de empresas y /docs siguen usables sin login. Con el flag apagado (el
    # default), sin sesion valida todo endpoint del tenant devuelve 401.
    demo_mode: bool = False
    # Vida de una sesion del panel (7 dias) y de un link de invitacion.
    session_ttl_hours: int = 24 * 7
    invite_ttl_hours: int = 24 * 7
    # URL del frontend: arma los links de invitacion que el propietario comparte.
    frontend_url: str = "http://localhost:3000"

    # --- Capa 4: horario laboral de referencia ---
    business_hours_start: int = 8
    business_hours_end: int = 20

    # --- Conector Gmail ---
    gmail_credentials_path: Path = Path("credentials.json")
    # Credencial de tipo "Aplicacion web", la que usa el boton del panel. Es un
    # archivo distinto del de escritorio (gmail_credentials_path, que usa el
    # camino por terminal) porque Google exige un tipo de cliente distinto para
    # cada flujo, con su URI de redireccion registrada.
    gmail_web_credentials_path: Path = Path("credentials_web.json")
    gmail_redirect_uri: str = "http://localhost:8000/api/connectors/gmail/callback"
    gmail_token_dir: Path = Path("data/gmail_tokens")
    gmail_backfill_days: int = 90
    # Minutos entre sincronizaciones automaticas. 0 = apagado, que es el default
    # a proposito: ni los tests ni `make api` deben golpear la API de Google por
    # sorpresa, y un token vencido generaria un error permanente sin que nadie
    # haya tocado nada. Para la demo, 15 es un valor razonable.
    gmail_sync_interval_minutes: int = 0
    # En false el conector es estrictamente de lectura. En true la plataforma
    # ESCRIBE etiquetas sobre la casilla real: requiere accion deliberada.
    gmail_enable_labels: bool = False

    # --- Conector Microsoft Graph (Outlook y Microsoft 365) ---
    # Credenciales de la app registrada en Microsoft Entra ID. Sin client_id el
    # boton "Conectar Outlook" responde 409 con los pasos del registro.
    ms_client_id: str = ""
    ms_client_secret: str = ""
    # "common" acepta cuentas de cualquier directorio y cuentas personales de
    # Outlook; un id de directorio restringe la app a una sola organizacion.
    ms_authority_tenant: str = "common"
    ms_redirect_uri: str = "http://localhost:8000/api/connectors/outlook/callback"
    ms_backfill_days: int = 90

    # --- Datos ---
    data_dir: Path = Path("data")
    spaphish_csv: Path = Path("data/raw/SpaPhish dataset-DiB.csv")
    random_seed: int = 42

    @property
    def layer_weights(self) -> dict[int, float]:
        """Pesos indexados por numero de capa, como los usa la fusion."""
        return {
            1: self.weight_behavior,
            2: self.weight_graph,
            3: self.weight_homograph,
            4: self.weight_temporal,
            5: self.weight_semantic,
        }

    def resolve(self, relative: Path | str) -> Path:
        """Resuelve una ruta relativa contra la raiz del repositorio.

        Evita que la ubicacion de los modelos y los datos dependa del
        directorio desde el que se invoco el proceso.
        """
        path = Path(relative)
        return path if path.is_absolute() else REPO_ROOT / path


class RiskLevel:
    """Niveles de riesgo. Se usan como valores literales en la API."""

    CLEAN = "limpio"
    SUSPICIOUS = "sospechoso"
    RISKY = "riesgoso"
    CRITICAL = "critico"

    ORDER = (CLEAN, SUSPICIOUS, RISKY, CRITICAL)


def warn_if_insecure(settings: Settings) -> list[str]:
    """Devuelve las advertencias de configuracion insegura, y las registra.

    Se llama al arrancar la API. La idea no es impedir el arranque -el prototipo
    tiene que poder correr con la configuracion de desarrollo- sino que quede
    dicho en el log, para que nadie despliegue con correo real creyendo que la
    anonimizacion lo protege cuando la clave es publica.
    """
    import logging

    avisos: list[str] = []

    if settings.master_key == DEFAULT_DEV_MASTER_KEY:
        avisos.append(
            "AP_MASTER_KEY tiene el valor de desarrollo, que es publico. Todas las "
            "claves de cifrado derivadas por tenant son calculables. Generar una "
            'propia con: python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )

    if settings.gmail_enable_labels:
        avisos.append(
            "AP_GMAIL_ENABLE_LABELS esta activo: la plataforma puede ESCRIBIR "
            "etiquetas en la casilla real del usuario."
        )

    if settings.llm_contrast_enabled and not settings.gemini_api_key:
        avisos.append(
            "AP_LLM_CONTRAST_ENABLED esta activo pero falta AP_GEMINI_API_KEY: el "
            "contraste remoto no se va a usar."
        )

    if settings.demo_mode:
        avisos.append(
            "AP_DEMO_MODE esta activo: cualquier cliente sin sesion puede actuar "
            "como propietario de cualquier tenant. Solo para la demo."
        )

    logger = logging.getLogger("antiphishing.config")
    for aviso in avisos:
        logger.warning("configuracion: %s", aviso)
    return avisos


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings_field = Field  # re-export comodo para modulos que extienden config
