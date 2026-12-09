import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _settings(**overrides):
    values = {
        "jwt_secret_key": "test-secret",
        "cors_origins": ["http://localhost:5173"],
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_groq_model_defaults_to_locked_qwen_model():
    assert _settings().groq_model == "qwen/qwen3.8-27b"


def test_app_name_defaults_to_mizu():
    assert _settings().app_name == "Mizu AI"


def test_groq_model_rejects_other_model_overrides():
    with pytest.raises(
        ValidationError,
        match="GROQ_MODEL is locked to qwen/qwen3.8-27b",
    ):
        _settings(groq_model="llama-3.1-8b-instant")


def test_cors_origins_reject_wildcards_and_non_origin_paths():
    with pytest.raises(ValidationError, match="explicit HTTP\\(S\\) origins"):
        _settings(cors_origins=["*"])

    with pytest.raises(ValidationError, match="explicit HTTP\\(S\\) origins"):
        _settings(cors_origins=["https://example.com/app"])


def test_cors_origins_are_normalized_and_deduplicated():
    config = _settings(
        cors_origins=[
            "https://example.com/",
            "https://example.com",
        ]
    )

    assert config.cors_origins == ["https://example.com"]


def test_production_configuration_requires_provider_credentials_and_https():
    with pytest.raises(
        ValidationError,
        match="Invalid production configuration",
    ):
        _settings(
            environment="production",
            jwt_secret_key="short",
            groq_api_key=None,
            database_provider="supabase",
            supabase_url=None,
            supabase_service_role_key=None,
            cors_origins=["http://localhost:5173"],
        )


def test_valid_production_configuration_is_accepted():
    config = _settings(
        environment="production",
        jwt_secret_key="s" * 40,
        groq_api_key="configured",
        cartesia_api_key="configured",
        cartesia_english_voice_id="english-voice-id",
        cartesia_hindi_voice_id="hindi-voice-id",
        database_provider="supabase",
        supabase_url="https://project.supabase.co",
        supabase_service_role_key="configured",
        cors_origins=["https://mizu.example.com"],
    )

    assert config.environment == "production"


def test_cartesia_requires_explicit_language_voice_ids():
    with pytest.raises(
        ValidationError,
        match="CARTESIA_ENGLISH_VOICE_ID.*CARTESIA_HINDI_VOICE_ID",
    ):
        _settings(
            cartesia_api_key="configured",
            cartesia_english_voice_id=None,
            cartesia_hindi_voice_id=None,
        )


def test_english_cartesia_voice_default_is_locked():
    config = _settings()

    assert (
        config.cartesia_english_voice_id
        == "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4"
    )


def test_production_requires_cartesia_or_explicit_fallback():
    with pytest.raises(
        ValidationError,
        match="CARTESIA_API_KEY is required",
    ):
        _settings(
            environment="production",
            jwt_secret_key="s" * 40,
            groq_api_key="configured",
            database_provider="supabase",
            supabase_url="https://project.supabase.co",
            supabase_service_role_key="configured",
            cors_origins=["https://mizu.example.com"],
        )

    config = _settings(
        environment="production",
        jwt_secret_key="s" * 40,
        groq_api_key="configured",
        cartesia_fallback_enabled=True,
        database_provider="supabase",
        supabase_url="https://project.supabase.co",
        supabase_service_role_key="configured",
        cors_origins=["https://mizu.example.com"],
    )
    assert config.cartesia_fallback_enabled is True
