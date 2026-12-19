from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    secret_key: str = "dev-only-change-me-in-production-min-32-chars"
    access_token_expire_minutes: int = 480

    database_url: str = "sqlite:///./staffline_local.db"
    upload_dir: str = "./private_uploads"
    max_upload_bytes: int = 5 * 1024 * 1024  # 5 MiB
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        return Path(self.upload_dir).resolve()

    def validate_runtime_security(self) -> None:
        if self.app_env.lower() not in {"development", "test"}:
            if (
                self.secret_key.startswith("dev-only-")
                or self.secret_key.startswith("change-me-")
                or len(self.secret_key) < 32
            ):
                raise RuntimeError(
                    "SECRET_KEY must be set to a unique >=32-character secret outside development/test."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
