from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Self

import httpx

from config.settings import Settings
from prioritizer.application.compute_priority.handler import ComputePriority
from prioritizer.application.ports.clock import Clock
from prioritizer.application.ports.config_provider import ConfigProvider
from prioritizer.application.ports.inputs_reader import InputsReader
from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.clock import SystemClock
from prioritizer.infrastructure.config.catalog_provider import CatalogConfigProvider
from prioritizer.infrastructure.config.file_provider import FileConfigProvider
from prioritizer.infrastructure.inputs.bigquery_reader import (
    BigQueryInputsReader,
    bigquery_query_runner,
)
from prioritizer.infrastructure.inputs.fake_reader import FakeInputsReader
from prioritizer.infrastructure.inputs.synthetic import FAKE_MONTHS, generate_rows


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


def build_inputs_reader(settings: Settings) -> InputsReader:
    if settings.inputs_source == "bigquery":
        assert settings.bigquery_project and settings.bigquery_dataset
        table = f"{settings.bigquery_project}.{settings.bigquery_dataset}.{settings.bigquery_table}"
        return BigQueryInputsReader(bigquery_query_runner(settings.bigquery_project), table=table)
    if settings.fake_inputs_path is not None:
        return FakeInputsReader.from_file(settings.fake_inputs_path)
    end = Month.parse(settings.fake_end_month)
    return FakeInputsReader(generate_rows(seed=settings.fake_seed, end=end, months=FAKE_MONTHS))


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    config_provider: ConfigProvider
    inputs_reader: InputsReader
    clock: Clock

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(
            settings=settings,
            config_provider=build_config_provider(settings),
            inputs_reader=build_inputs_reader(settings),
            clock=SystemClock(),
        )

    def with_clock(self, clock: Clock) -> Self:
        return replace(self, clock=clock)

    @property
    def config_source(self) -> str:
        return self.settings.config_source

    @property
    def inputs_source(self) -> str:
        return self.settings.inputs_source

    async def call[C, R](
        self, build: Callable[["Container"], Callable[[C], Awaitable[R]]], command: C
    ) -> R:
        """Builds the handler from the container's ports and awaits it on the command."""
        return await build(self)(command)

    async def query[R](self, read: Callable[[ConfigProvider], Awaitable[R]]) -> R:
        return await read(self.config_provider)


def build_compute_priority(container: Container) -> ComputePriority:
    return ComputePriority(
        container.inputs_reader,
        container.config_provider,
        container.clock,
        history_months=container.settings.history_months,
    )
