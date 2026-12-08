from datetime import UTC, datetime

import pytest

from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.bigquery_export import (
    FakeWarehouse,
    SchemaMismatch,
    TableRef,
    export_records,
    schema_mismatches,
)
from prioritizer.infrastructure.inputs.bigquery_table import CLUSTERING_FIELDS, SCHEMA, Column
from prioritizer.infrastructure.inputs.synthetic import generate_rows, synthetic_records

REF = TableRef(project="proj", dataset="ds", table="inputs")
RECORDS = synthetic_records(generate_rows(seed=7, end=Month(2026, 3), months=2))


def test_the_table_ref_is_fully_qualified() -> None:
    assert REF.dataset_id == "proj.ds"
    assert REF.table_id == "proj.ds.inputs"


def test_creates_the_dataset_and_the_partitioned_clustered_table_then_loads() -> None:
    warehouse = FakeWarehouse()

    result = export_records(warehouse, REF, RECORDS, location="EU")

    assert (result.dataset_created, result.table_created) == (True, True)
    assert result.rows_loaded == len(RECORDS)
    assert warehouse.datasets == {"proj.ds": "EU"}
    table = warehouse.tables["proj.ds.inputs"]
    assert table.schema == SCHEMA
    assert table.partition_field == "month"
    assert table.clustering == CLUSTERING_FIELDS
    assert table.rows == RECORDS


def test_an_existing_dataset_and_table_are_reused_and_rows_appended() -> None:
    warehouse = FakeWarehouse()
    export_records(warehouse, REF, RECORDS, location="EU")

    again = export_records(warehouse, REF, RECORDS, location="EU")

    assert (again.dataset_created, again.table_created) == (False, False)
    assert len(warehouse.tables["proj.ds.inputs"].rows) == 2 * len(RECORDS)


def test_replace_overwrites_the_rows() -> None:
    warehouse = FakeWarehouse()
    export_records(warehouse, REF, RECORDS, location="EU")

    export_records(warehouse, REF, RECORDS[:3], location="EU", replace=True)

    assert warehouse.tables["proj.ds.inputs"].rows == RECORDS[:3]


def test_refuses_to_load_into_a_table_with_another_schema() -> None:
    warehouse = FakeWarehouse()
    warehouse.ensure_dataset("proj.ds", location="EU")
    warehouse.ensure_table("proj.ds.inputs", SCHEMA[:-1], partition_field="month", clustering=())

    with pytest.raises(SchemaMismatch, match="computed_at"):
        export_records(warehouse, REF, RECORDS, location="EU")
    assert warehouse.tables["proj.ds.inputs"].rows == []


def test_refuses_records_whose_columns_are_not_the_schema() -> None:
    record = dict(RECORDS[0])
    del record["country"]

    with pytest.raises(SchemaMismatch, match="country"):
        export_records(FakeWarehouse(), REF, [record], location="EU")


def test_legacy_type_names_and_default_modes_match_the_schema() -> None:
    actual = [
        Column(c.name, {"FLOAT64": "FLOAT"}.get(c.type, c.type), c.mode or "NULLABLE")
        for c in SCHEMA
    ]

    assert schema_mismatches(SCHEMA, actual) == []
    assert schema_mismatches(SCHEMA, [*actual[:-1], Column("computed_at", "DATE", "REQUIRED")])


def test_records_carry_the_timestamps_bigquery_loads() -> None:
    first = RECORDS[0]

    assert datetime.fromisoformat(first["computed_at"]) == datetime(2026, 3, 1, 2, tzinfo=UTC)
    assert first["month"] == "2026-02-01"
