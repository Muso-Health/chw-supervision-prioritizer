import json
from pathlib import Path

import pytest

from prioritizer.application.errors import ConfigUnavailable
from prioritizer.domain.config import ReaccreditationParams
from prioritizer.domain.errors import InvalidConfig
from prioritizer.infrastructure.config.file_provider import FileConfigProvider

ROOT = Path(__file__).resolve().parents[4]


async def test_the_committed_example_config_is_valid() -> None:
    config = await FileConfigProvider(ROOT / "config.example.json").active()

    assert config.peer_pool_level == "c10_site_uuid"
    assert config.predictor.model.value == "naive"
    assert len({c.weight for c in config.components}) == 1


async def test_the_example_scores_reaccreditation_out_of_20_with_a_pass_at_14() -> None:
    config = await FileConfigProvider(ROOT / "config.example.json").active()

    [transform] = [
        c.transform for c in config.components if isinstance(c.transform, ReaccreditationParams)
    ]
    assert isinstance(transform, ReaccreditationParams)
    assert (transform.min_score, transform.max_score) == (0, 20)
    assert transform.pass_threshold == 14


async def test_a_missing_file_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(ConfigUnavailable):
        await FileConfigProvider(tmp_path / "none.json").active()


async def test_malformed_json_is_unavailable(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{")
    with pytest.raises(ConfigUnavailable):
        await FileConfigProvider(path).active()


async def test_an_invalid_config_is_reported_as_such(tmp_path: Path) -> None:
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps({"config_version": "1", "components": []}))
    with pytest.raises(InvalidConfig):
        await FileConfigProvider(path).active()
