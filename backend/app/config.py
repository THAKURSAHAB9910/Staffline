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
    storage_backend: str = "local"  # local | supabase
    upload_dir: str = "./private_uploads"
    max_upload_bytes: int = 5 * 1024 * 1024  # 5 MiB
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = "staffline-private-uploads"
    cors_origins: str = "http://localhost:3000"

    # Policy Intelligence embedding & LLM settings
    policy_embedding_provider: str = "deterministic_hash"
    policy_embedding_model: str = "hash-blake2b-64"
    policy_embedding_dimensions: int = 64
    policy_embedding_api_key: str | None = None
    policy_embedding_base_url: str = "https://api.openai.com/v1"

    policy_llm_provider: str = "deterministic"
    policy_llm_model: str = "deterministic-grounded-v1"
    policy_llm_api_key: str | None = None
    policy_llm_base_url: str = "https://api.openai.com/v1"
    policy_llm_timeout_seconds: float = 15.0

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
        if self.storage_backend.strip().lower() == "supabase":
            if not self.supabase_url or not self.supabase_service_role_key:
                raise RuntimeError(
                    "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required when STORAGE_BACKEND=supabase."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
