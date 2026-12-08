from dataclasses import dataclass

from prioritizer.application.errors import ConfigInvalid
from prioritizer.application.ports.config_provider import ConfigProvider
from prioritizer.domain.config import PrioritizerConfig
from prioritizer.domain.errors import InvalidConfig


@dataclass(frozen=True, slots=True)
class ActiveConfigView:
    config_version: str
    criteria: tuple[str, ...]


async def load_config(provider: ConfigProvider) -> PrioritizerConfig:
    """The active config; ConfigUnavailable or ConfigInvalid otherwise."""
    try:
        return await provider.active()
    except InvalidConfig as exc:
        raise ConfigInvalid(exc.errors) from exc


async def read_active_config(provider: ConfigProvider) -> ActiveConfigView:
    config = await load_config(provider)
    return ActiveConfigView(config_version=config.config_version, criteria=config.criteria)
