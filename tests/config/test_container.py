import json
from pathlib import Path

import pytest

from config.container import Container
from config.settings import Settings
from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.config.catalog_provider import CatalogConfigProvider
from prioritizer.infrastructure.config.file_provider import FileConfigProvider
from prioritizer.infrastructure.inputs.bigquery_reader import BigQueryInputsReader
from prioritizer.infrastructure.inputs.fake_reader import FakeInputsReader
from prioritizer.infrastructure.inputs.synthetic import generate_rows, synthetic_records


def test_defaults_wire_the_file_config_and_the_synthetic_inputs() -> None:
    container = Container.from_settings(Settings())

    assert isinstance(container.config_provider, FileConfigProvider)
    assert isinstance(container.inputs_reader, FakeInputsReader)


def test_catalog_settings_wire_the_catalog_provider() -> None:
    settings = Settings(
        config_source="catalog",
        catalog_base_url="https://catalog.test",
        catalog_api_key="k",  # type: ignore[arg-type]
        catalog_ai_system_slug="prioritizer",
    )

    assert isinstance(Container.from_settings(settings).config_provider, CatalogConfigProvider)


async def test_a_seed_file_feeds_the_fake_reader(tmp_path: Path) -> None:
    rows = generate_rows(seed=11, end=Month(2026, 2), months=2)
    path = tmp_path / "rows.json"
    path.write_text(json.dumps(synthetic_records(rows)))

    site = rows[0].placement.site_uuid
    assert site is not None
    container = Container.from_settings(Settings(fake_inputs_path=path))
    read = await container.inputs_reader.read("c10_site_uuid", site, Month(2026, 2).window(2))

    assert {r.chw_id for r in read} <= {r.chw_id for r in rows}
    assert read


def test_bigquery_source_requires_project_and_dataset() -> None:
    with pytest.raises(ValueError, match="PRIORITIZER_BIGQUERY_PROJECT"):
        Settings(inputs_source="bigquery")


def test_the_bigquery_reader_reads_project_dataset_and_table_from_settings() -> None:
    settings = Settings(
        inputs_source="bigquery",
        bigquery_project="proj",
        bigquery_dataset="ds",
        bigquery_table="inputs",
    )

    reader = Container.from_settings(settings).inputs_reader

    assert isinstance(reader, BigQueryInputsReader)
    assert reader.table == "proj.ds.inputs"


def test_the_bigquery_reader_defaults_to_the_real_table_name() -> None:
    settings = Settings(inputs_source="bigquery", bigquery_project="p", bigquery_dataset="d")

    reader = Container.from_settings(settings).inputs_reader

    assert isinstance(reader, BigQueryInputsReader)
    assert reader.table == "p.d.mali_rci_c40_chw_level_supervision_priority_inputs"
