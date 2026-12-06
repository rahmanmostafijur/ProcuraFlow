"""The Copilot settings: off by default, and a half-configured real deployment fails at start-up."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.config import Settings

BASE = {"environment": "test", "jwt_secret_key": "test-only-secret-key-0123456789abcdef0123456789abcdef"}
AWS_COMPLETE = {
    "copilot_enabled": True,
    "copilot_provider": "aws",
    "copilot_chat_model_id": "chat-model-id",
    "copilot_embedding_model_id": "embedding-model-id",
    "copilot_pinecone_api_key": "pinecone-key-for-test-only",
    "copilot_pinecone_index_name": "procuraflow-test",
}


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **{**BASE, **overrides})  # type: ignore[arg-type]


def test_the_copilot_is_off_by_default_and_needs_no_configuration() -> None:
    settings = _settings()

    assert settings.copilot_enabled is False
    assert settings.copilot_aws_region == "us-east-1"
    assert settings.copilot_embedding_dimension == 1024


def test_a_complete_aws_configuration_is_accepted() -> None:
    settings = _settings(**AWS_COMPLETE)

    assert settings.copilot_enabled is True
    assert settings.copilot_provider == "aws"


@pytest.mark.parametrize(
    "missing",
    ["copilot_chat_model_id", "copilot_embedding_model_id", "copilot_pinecone_api_key", "copilot_pinecone_index_name"],
)
def test_enabling_the_aws_provider_without_a_required_setting_is_refused(missing: str) -> None:
    config = {key: value for key, value in AWS_COMPLETE.items() if key != missing}

    with pytest.raises(ValidationError) as error:
        _settings(**config)

    assert missing.upper() in str(error.value)


def test_a_blank_required_setting_counts_as_missing() -> None:
    with pytest.raises(ValidationError):
        _settings(**{**AWS_COMPLETE, "copilot_pinecone_index_name": "   "})


def test_the_fake_provider_needs_no_credentials_locally() -> None:
    settings = _settings(copilot_enabled=True, copilot_provider="fake")

    assert settings.copilot_provider == "fake"


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_the_fake_provider_is_refused_outside_development_and_test(environment: str) -> None:
    with pytest.raises(ValidationError) as error:
        _settings(
            environment=environment,
            jwt_secret_key="Zk3p9Qw7Lm2Vx8Rt5Yb1Nc6Hd4Jf0Sg-aBcDeFgHiJkLm",
            database_url="postgresql+asyncpg://procuraflow:a-strong-db-password-1@db.example.com/procuraflow",
            copilot_enabled=True,
            copilot_provider="fake",
        )

    assert "COPILOT_PROVIDER=fake" in str(error.value)


def test_a_disabled_copilot_does_not_validate_provider_settings() -> None:
    settings = _settings(copilot_enabled=False, copilot_provider="aws")

    assert settings.copilot_enabled is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("copilot_embedding_dimension", 0),
        ("copilot_request_timeout_seconds", 0),
        ("copilot_max_retries", -1),
        ("copilot_top_k", 0),
        ("copilot_chunk_size", 50),
        ("copilot_min_relevance", 1.5),
        ("copilot_ask_limit_per_hour", 0),
    ],
)
def test_out_of_range_limits_are_refused(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _settings(**{field: value})


def test_the_chunk_overlap_must_be_smaller_than_the_chunk() -> None:
    with pytest.raises(ValidationError):
        _settings(copilot_chunk_size=200, copilot_chunk_overlap=200)


def test_prices_are_decimals_and_optional() -> None:
    unset = _settings()
    priced = _settings(copilot_price_chat_input_per_1k="0.003", copilot_price_chat_output_per_1k="0.015")

    assert unset.copilot_price_chat_input_per_1k is None
    assert priced.copilot_price_chat_input_per_1k == Decimal("0.003")
    assert isinstance(priced.copilot_price_chat_output_per_1k, Decimal)


def test_a_negative_price_is_refused() -> None:
    with pytest.raises(ValidationError):
        _settings(copilot_price_embed_per_1k="-0.1")
