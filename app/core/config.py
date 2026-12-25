"""Application settings, loaded from environment variables (and `.env` in local dev)."""

from functools import lru_cache
from typing import Literal

from pydantic import (
    Field,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Snapfeed API"
    app_version: str = "0.1.0"
    environment: Environment = "local"

    api_v1_prefix: str = "/api/v1"

    log_level: LogLevel = "INFO"
    log_json: bool = True

    cors_origins: list[str] = Field(default_factory=list)

    database_url: PostgresDsn = PostgresDsn(
        "postgresql+asyncpg://snapfeed:snapfeed@localhost:5432/snapfeed"
    )
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_timeout_seconds: float = Field(default=30.0, gt=0)
    db_echo: bool = False

    # Authentication. JWT_SECRET_KEY is required outside local/test; locally a random
    # key is generated at startup (tokens then stop working when the API restarts).
    jwt_secret_key: SecretStr | None = Field(default=None, min_length=32)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "snapfeed-api"
    jwt_audience: str = "snapfeed"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=30, ge=1, le=90)

    # Background jobs (Celery). Redis is the broker; task results aren't stored.
    redis_url: RedisDsn = RedisDsn("redis://localhost:6379/0")
    # Enqueueing gives up after this long so a Redis outage can't stall requests.
    job_enqueue_timeout_seconds: float = Field(default=2.0, gt=0)

    # Media storage (Cloudinary). Uploads return 503 until all three are set.
    cloudinary_cloud_name: str | None = None
    cloudinary_api_key: str | None = None
    cloudinary_api_secret: SecretStr | None = None
    cloudinary_folder: str = "snapfeed/posts"
    cloudinary_timeout_seconds: float = Field(default=60.0, gt=0)

    # Defaults match Cloudinary's free-plan per-file limits.
    max_image_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    max_video_bytes: int = Field(default=100 * 1024 * 1024, gt=0)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @field_validator("jwt_secret_key", mode="before")
    @classmethod
    def _blank_secret_means_unset(cls, value: object) -> object:
        # `JWT_SECRET_KEY=` (as copied from .env.example) means "not set", not "".
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _require_jwt_secret_when_deployed(self) -> "Settings":
        if self.environment in {"staging", "production"} and self.jwt_secret_key is None:
            raise ValueError("JWT_SECRET_KEY must be set in staging and production.")
        return self

    @property
    def cloudinary_configured(self) -> bool:
        return bool(
            self.cloudinary_cloud_name and self.cloudinary_api_key and self.cloudinary_api_secret
        )

    # Headroom for multipart boundaries and form fields around the largest file.
    request_body_overhead_bytes: int = Field(default=1024 * 1024, ge=0)

    @property
    def max_request_body_bytes(self) -> int:
        return max(self.max_image_bytes, self.max_video_bytes) + self.request_body_overhead_bytes

    @property
    def docs_enabled(self) -> bool:
        return not self.is_production


@lru_cache
def get_settings() -> Settings:
    return Settings()
