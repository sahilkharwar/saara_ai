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
        database_provider="supabase",
        supabase_url="https://project.supabase.co",
        supabase_service_role_key="configured",
        cors_origins=["https://saara.example.com"],
    )

    assert config.environment == "production"
