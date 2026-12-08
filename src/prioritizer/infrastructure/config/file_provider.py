import json
from pathlib import Path

from prioritizer.application.errors import ConfigUnavailable
from prioritizer.domain.config import PrioritizerConfig


class FileConfigProvider:
    def __init__(self, path: Path) -> None:
        self._path = path

    async def active(self) -> PrioritizerConfig:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigUnavailable(f"config file {self._path} cannot be read") from exc
        except json.JSONDecodeError as exc:
            raise ConfigUnavailable(f"config file {self._path} is not valid JSON") from exc
        return PrioritizerConfig.from_mapping(data)
