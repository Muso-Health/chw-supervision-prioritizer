from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Self

import httpx

from config.settings import Settings
from prioritizer.application.ports.config_provider import ConfigProvider
from prioritizer.infrastructure.config.catalog_provider import CatalogConfigProvider
from prioritizer.infrastructure.config.file_provider import FileConfigProvider


def build_config_provider(settings: Settings) -> ConfigProvider:
    if settings.config_source == "catalog":
        assert settings.catalog_base_url and settings.catalog_api_key
        assert settings.catalog_ai_system_slug
        client = httpx.AsyncClient(
            base_url=settings.catalog_base_url,
            timeout=settings.catalog_timeout_seconds,
            follow_redirects=False,
        )
        return CatalogConfigProvider(
            client,
            slug=settings.catalog_ai_system_slug,
            api_key=settings.catalog_api_key.get_secret_value(),
            cache_seconds=settings.catalog_cache_seconds,
        )
    return FileConfigProvider(settings.config_path)


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    config_provider: ConfigProvider

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(settings=settings, config_provider=build_config_provider(settings))

    @property
    def config_source(self) -> str:
        return self.settings.config_source

    @property
    def inputs_source(self) -> str:
        return self.settings.inputs_source

    async def query[R](self, read: Callable[[ConfigProvider], Awaitable[R]]) -> R:
        return await read(self.config_provider)
