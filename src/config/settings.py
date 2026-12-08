from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_PREFIX = "REPLACE_WITH_"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRIORITIZER_", extra="ignore")

    config_source: Literal["file", "catalog"] = "file"
    config_path: Path = Path("config.example.json")
    catalog_base_url: str | None = None
    catalog_api_key: SecretStr | None = None
    catalog_ai_system_slug: str | None = None
    catalog_timeout_seconds: float = 10.0
    catalog_cache_seconds: float = 60.0

    inputs_source: Literal["fake", "bigquery"] = "fake"
    history_months: int = 6
    fake_seed: int = 7
    fake_end_month: str = "2026-11"
    fake_inputs_path: Path | None = None
    bigquery_project: str | None = None
    bigquery_dataset: str | None = None
    bigquery_table: str = "mali_rci_c40_chw_level_supervision_priority_inputs"

    trial_credential: SecretStr | None = None
    trial_credential_header: str = "X-Api-Key"
    public_base_url: str | None = None

    @model_validator(mode="after")
    def _sources_are_complete(self) -> Self:
        if self.config_source == "catalog":
            missing = [
                f"PRIORITIZER_{name.upper()}"
                for name in ("catalog_base_url", "catalog_api_key", "catalog_ai_system_slug")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"config_source=catalog needs {', '.join(missing)}")
            if str(self.catalog_ai_system_slug).startswith(PLACEHOLDER_PREFIX):
                raise ValueError(
                    "config_source=catalog needs a real PRIORITIZER_CATALOG_AI_SYSTEM_SLUG, "
                    "not the deploy config placeholder"
                )
        if self.inputs_source == "bigquery":
            missing = [
                f"PRIORITIZER_{name.upper()}"
                for name in ("bigquery_project", "bigquery_dataset", "bigquery_table")
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(f"inputs_source=bigquery needs {', '.join(missing)}")
        if not 1 <= self.history_months <= 24:
            raise ValueError("history_months must be within 1..24")
        return self
