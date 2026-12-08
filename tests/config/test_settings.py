import pytest

from config.settings import Settings


def test_defaults_need_no_external_service() -> None:
    settings = Settings()
    assert settings.config_source == "file"
    assert settings.inputs_source == "fake"
    assert settings.trial_credential_header == "X-Api-Key"


def test_env_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIORITIZER_HISTORY_MONTHS", "4")
    assert Settings().history_months == 4


def test_catalog_source_requires_its_connection_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PRIORITIZER_CONFIG_SOURCE", "catalog")
    monkeypatch.setenv("PRIORITIZER_CATALOG_BASE_URL", "https://catalog.test")
    with pytest.raises(ValueError, match="PRIORITIZER_CATALOG_API_KEY"):
        Settings()
