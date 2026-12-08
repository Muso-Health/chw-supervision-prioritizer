import pytest

from config.settings import Settings


def test_defaults_need_no_external_service() -> None:
    settings = Settings()
    assert settings.config_source == "file"
    assert settings.inputs_source == "fake"
    assert settings.trial_credential_header == "X-Api-Key"


def test_env_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIORITIZER_CONFIG_SOURCE", "catalog")
    assert Settings().config_source == "catalog"
