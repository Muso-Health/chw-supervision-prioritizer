from dataclasses import dataclass
from typing import Self

from config.settings import Settings


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(settings=settings)

    @property
    def config_source(self) -> str:
        return self.settings.config_source

    @property
    def inputs_source(self) -> str:
        return self.settings.inputs_source
