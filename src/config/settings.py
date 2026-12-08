from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRIORITIZER_", extra="ignore")

    config_source: Literal["file", "catalog"] = "file"
    inputs_source: Literal["fake", "bigquery"] = "fake"

    trial_credential: SecretStr | None = None
    trial_credential_header: str = "X-Api-Key"
    public_base_url: str | None = None
