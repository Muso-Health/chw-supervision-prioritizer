from typing import Protocol

from prioritizer.domain.config import PrioritizerConfig


class ConfigProvider(Protocol):
    async def active(self) -> PrioritizerConfig:
        """The active config. Raises ConfigUnavailable or InvalidConfig."""
        ...
