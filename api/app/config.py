import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Prompt Vault"
    database_url: str = os.getenv(
        "DATABASE_URL",
        "sqlite:///./promptvault.db",
    )
    master_key_file: str = os.getenv("MASTER_KEY_FILE", "./secrets/master.key")
    master_key_env: str = os.getenv("MASTER_KEY", "")

    session_cookie_name: str = "pv_session"
    csrf_cookie_name: str = "pv_csrf"
    session_ttl_hours: int = 168
    secure_cookies: bool = os.getenv("SECURE_COOKIES", "false").lower() == "true"

    login_max_attempts: int = 5
    login_lockout_minutes: int = 15
    default_daily_spend_cap_usd: float = 10.00
    auto_file_confidence_threshold: float = 0.85
    duplicate_similarity_threshold: float = 0.92

    backup_retention_days: int = 14
    backup_dir: str = os.getenv("BACKUP_DIR", "/tmp/pv_backups")
    export_dir: str = os.getenv("EXPORT_DIR", "/tmp/pv_exports")
    model_profiles_dir: str = os.getenv(
        "MODEL_PROFILES_DIR",
        str(Path(__file__).resolve().parents[2] / "model-profiles"),
    )


settings = Settings()
