from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
GROQ_MODEL = "qwen/qwen3.8-27b"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Mizu AI"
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
    groq_model: str = GROQ_MODEL
    groq_temperature: float = Field(default=0.7, ge=0, le=2)
    groq_max_tokens: int = Field(default=1024, ge=1, le=8192)

    # Text to speech
    tts_provider: Literal["edge", "cartesia"] = "edge"
    cartesia_api_key: str | None = None
    cartesia_model: str = "sonic-3.6"
    cartesia_hindi_voice_id: str | None = None
    cartesia_english_voice_id: str | None = (
        "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4"
    )
    cartesia_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)
    cartesia_fallback_enabled: bool = False
    edge_tts_english_voice: str = "en-IN-NeerjaNeural"
    edge_tts_hindi_voice: str = "hi-IN-SwaraNeural"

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

    @field_validator("groq_model")
    @classmethod
    def validate_groq_model(cls, model: str) -> str:
        if model != GROQ_MODEL:
            raise ValueError(
                f"GROQ_MODEL is locked to {GROQ_MODEL}."
            )
        return model

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        errors = []
        if (
            self.tts_provider == "cartesia"
            and self.cartesia_api_key
            and self.cartesia_api_key.strip()
        ):
            if not self.cartesia_model.strip():
                errors.append("CARTESIA_MODEL must not be empty")
            if not self.cartesia_english_voice_id or not (
                self.cartesia_english_voice_id.strip()
            ):
                errors.append(
                    "CARTESIA_ENGLISH_VOICE_ID is required when Cartesia is configured"
                )
            if not self.cartesia_hindi_voice_id or not (
                self.cartesia_hindi_voice_id.strip()
            ):
                errors.append(
                    "CARTESIA_HINDI_VOICE_ID is required when Cartesia is configured"
                )

        if not self.edge_tts_english_voice.strip().startswith("en-"):
            errors.append("EDGE_TTS_ENGLISH_VOICE must use an English locale")
        if not self.edge_tts_hindi_voice.strip().startswith("hi-"):
            errors.append("EDGE_TTS_HINDI_VOICE must use a Hindi locale")

        is_production = self.environment.strip().lower() in {
            "prod",
            "production",
        }
        if not is_production:
            if errors:
                raise ValueError(
                    "Invalid voice configuration: " + "; ".join(errors)
                )
            return self

        if len(self.jwt_secret_key.strip()) < 32:
            errors.append("JWT_SECRET_KEY must be at least 32 characters")
        if not self.groq_api_key or not self.groq_api_key.strip():
            errors.append("GROQ_API_KEY is required")
        if (
            self.tts_provider == "cartesia"
            and (
                not self.cartesia_api_key
                or not self.cartesia_api_key.strip()
            )
            and not self.cartesia_fallback_enabled
        ):
            errors.append(
                "CARTESIA_API_KEY is required when TTS_PROVIDER=cartesia unless the Edge TTS fallback is explicitly enabled"
            )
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