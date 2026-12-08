from prioritizer.application.errors import ConfigUnavailable
from prioritizer.domain.config import PrioritizerConfig


class FakeConfigProvider:
    def __init__(self, config: PrioritizerConfig | None) -> None:
        self._config = config

    async def active(self) -> PrioritizerConfig:
        if self._config is None:
            raise ConfigUnavailable("no config")
        return self._config
