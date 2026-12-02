from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Saara AI"
    app_version: str = "0.1.0"
    environment: str = "development"

    # Audio upload limits
    max_audio_size_bytes: int = Field(
        default=15 * 1024 * 1024,
        ge=1024,
        le=100 * 1024 * 1024,
    )
    rate_limit_default_per_minute: int = Field(default=120, ge=1, le=10000)
    rate_limit_auth_per_minute: int = Field(default=10, ge=1, le=1000)
    rate_limit_voice_per_minute: int = Field(default=20, ge=1, le=1000)

    # Database selection
    database_provider: Literal["mongodb", "supabase"] = "mongodb"

    # MongoDB
    mongodb_uri: str | None = None
    mongodb_database: str = "voicesense"

    # Supabase
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None

    # Groq AI
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    groq_temperature: float = Field(default=0.7, ge=0, le=2)
    groq_max_tokens: int = Field(default=1024, ge=1, le=8192)

    # CORS
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # JWT authentication
    jwt_secret_key: str = Field(...)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(
        default=30,
        ge=1,
        le=1440,
    )

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, origins: list[str]) -> list[str]:
        if not origins:
            raise ValueError("CORS_ORIGINS must contain at least one origin.")

        normalized_origins = []
        for origin in origins:
            if not isinstance(origin, str) or "*" in origin:
                raise ValueError(
                    "CORS_ORIGINS must contain explicit HTTP(S) origins."
                )
            try:
                parsed = urlsplit(origin)
                hostname = parsed.hostname
                parsed.port
            except ValueError as exc:
                raise ValueError(
                    "CORS_ORIGINS contains an invalid origin."
                ) from exc

            if (
                parsed.scheme not in {"http", "https"}
                or not hostname
                or parsed.username
                or parsed.password
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "CORS_ORIGINS must contain explicit HTTP(S) origins."
                )

            normalized = f"{parsed.scheme}://{parsed.netloc}"
            if normalized not in normalized_origins:
                normalized_origins.append(normalized)
        return normalized_origins

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        if self.environment.strip().lower() not in {"prod", "production"}:
            return self

        errors = []
        if len(self.jwt_secret_key.strip()) < 32:
            errors.append("JWT_SECRET_KEY must be at least 32 characters")
        if not self.groq_api_key or not self.groq_api_key.strip():
            errors.append("GROQ_API_KEY is required")
        if self.database_provider == "supabase":
            if not self.supabase_url or not self.supabase_url.strip():
                errors.append("SUPABASE_URL is required")
            if (
                not self.supabase_service_role_key
                or not self.supabase_service_role_key.strip()
            ):
                errors.append("SUPABASE_SERVICE_ROLE_KEY is required")
        elif not self.mongodb_uri or not self.mongodb_uri.strip():
            errors.append("MONGODB_URI is required")

        if any(not origin.startswith("https://") for origin in self.cors_origins):
            errors.append("production CORS origins must use HTTPS")

        if errors:
            raise ValueError(
                "Invalid production configuration: " + "; ".join(errors)
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()