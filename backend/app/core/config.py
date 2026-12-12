from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration, read from environment variables (or a local .env file)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", pattern="^(development|test|production)$")
    database_url: str = "postgresql+psycopg://finance:finance@localhost:5432/finance"

    # Comma-separated list of allowed browser origins for CORS.
    cors_origins: str = "http://localhost:5173"

    session_ttl_minutes: int = Field(default=720, ge=5, le=60 * 24 * 30)
    session_cookie_name: str = "pft_session"
    csrf_cookie_name: str = "pft_csrf"
    # Must be true in production (HTTPS). Local HTTP development needs false.
    cookie_secure: bool = False

    default_currency: str = Field(default="KZT", pattern="^[A-Z]{3}$")
    default_timezone: str = "Asia/Almaty"

    # Rate limit for login/registration: attempts per window per client IP + email.
    auth_rate_limit_attempts: int = Field(default=10, ge=1)
    auth_rate_limit_window_seconds: int = Field(default=300, ge=1)

    max_request_bytes: int = Field(default=3 * 1024 * 1024, ge=1024)
    csv_max_bytes: int = Field(default=2 * 1024 * 1024, ge=1024)
    csv_max_rows: int = Field(default=5000, ge=1)

    recurring_worker_interval_seconds: int = Field(default=900, ge=10)

    @field_validator("default_timezone")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        from zoneinfo import ZoneInfo

        ZoneInfo(value)  # raises if unknown
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
