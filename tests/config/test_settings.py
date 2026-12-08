import pytest
from pydantic import SecretStr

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


def test_the_bigquery_table_defaults_to_the_real_inputs_table() -> None:
    assert Settings().bigquery_table == "mali_rci_c40_chw_level_supervision_priority_inputs"


def test_the_bigquery_table_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIORITIZER_BIGQUERY_TABLE", "other_inputs")
    assert Settings().bigquery_table == "other_inputs"


def test_the_bigquery_source_refuses_an_empty_table() -> None:
    with pytest.raises(ValueError, match="PRIORITIZER_BIGQUERY_TABLE"):
        Settings(
            inputs_source="bigquery", bigquery_project="p", bigquery_dataset="d", bigquery_table=""
        )


def test_the_catalog_source_refuses_the_placeholder_ai_system_slug() -> None:
    with pytest.raises(ValueError, match="PRIORITIZER_CATALOG_AI_SYSTEM_SLUG"):
        Settings(
            config_source="catalog",
            catalog_base_url="https://catalog.test",
            catalog_api_key=SecretStr("k"),
            catalog_ai_system_slug="REPLACE_WITH_CATALOG_AI_SYSTEM_SLUG",
        )


def test_the_file_source_ignores_the_placeholder_ai_system_slug() -> None:
    settings = Settings(catalog_ai_system_slug="REPLACE_WITH_CATALOG_AI_SYSTEM_SLUG")
    assert settings.config_source == "file"
