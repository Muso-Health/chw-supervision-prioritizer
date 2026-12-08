import pytest

from prioritizer.application.errors import ConfigUnavailable
from prioritizer.domain.config import PrioritizerConfig
from prioritizer.infrastructure.config.fake_provider import FakeConfigProvider

CONFIG = PrioritizerConfig.from_mapping(
    {
        "config_version": "1",
        "components": [
            {
                "slot": "i1",
                "indicator_id": "x",
                "criterion": "coverage",
                "weight": 1,
                "normalization": "direct",
            }
        ],
    }
)


async def test_returns_its_config() -> None:
    assert await FakeConfigProvider(CONFIG).active() is CONFIG


async def test_without_config_it_is_unavailable() -> None:
    with pytest.raises(ConfigUnavailable):
        await FakeConfigProvider(None).active()
