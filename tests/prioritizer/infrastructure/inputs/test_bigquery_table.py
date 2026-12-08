from prioritizer.infrastructure.inputs.bigquery_table import (
    CLUSTERING_FIELDS,
    PARTITION_FIELD,
    SCHEMA,
    create_table_ddl,
)
from prioritizer.infrastructure.inputs.records import COLUMNS
from tests.prioritizer.infrastructure.inputs.test_records import CANONICAL

DDL = """CREATE TABLE IF NOT EXISTS `p.d.t` (
  month DATE NOT NULL,
  c40_chw_area_uuid STRING,
  c40_chw_area_name STRING,
  cscom_area STRING,
  c40_chw_id STRING NOT NULL,
  c40_chw_name STRING,
  c30_supervisor_area_uuid STRING,
  c30_supervisor_area_name STRING,
  c30_supervisor_uuid STRING,
  c30_supervisor_name STRING,
  c20_health_area_uuid STRING,
  c20_health_area_name STRING,
  c10_site_uuid STRING,
  c10_site_name STRING,
  country STRING NOT NULL,
  definition_created_at TIMESTAMP NOT NULL,
  i1 FLOAT64,
  i2 FLOAT64,
  i3 FLOAT64,
  i4 FLOAT64,
  i5 FLOAT64,
  i6 FLOAT64,
  i7 FLOAT64,
  i8 FLOAT64,
  i9 FLOAT64,
  i10 FLOAT64,
  i11 FLOAT64,
  i12 FLOAT64,
  i13 FLOAT64,
  i14 FLOAT64,
  i15 FLOAT64,
  i16 FLOAT64,
  computed_at TIMESTAMP NOT NULL
)
PARTITION BY month
CLUSTER BY country, c10_site_uuid, c30_supervisor_area_uuid, c40_chw_id;
"""


def test_the_schema_follows_the_canonical_column_order() -> None:
    assert tuple(c.name for c in SCHEMA) == CANONICAL == COLUMNS


def test_only_the_canonical_columns_are_required() -> None:
    required = {c.name for c in SCHEMA if c.mode == "REQUIRED"}

    assert required == {"month", "c40_chw_id", "country", "definition_created_at", "computed_at"}
    assert {c.mode for c in SCHEMA} == {"REQUIRED", "NULLABLE"}


def test_the_column_types() -> None:
    types = {c.name: c.type for c in SCHEMA}

    assert types["month"] == "DATE"
    assert types["definition_created_at"] == types["computed_at"] == "TIMESTAMP"
    assert {types[f"i{n}"] for n in range(1, 17)} == {"FLOAT64"}
    assert types["country"] == types["c10_site_uuid"] == "STRING"


def test_partitioned_by_month_and_clustered_down_the_hierarchy() -> None:
    assert PARTITION_FIELD == "month"
    assert CLUSTERING_FIELDS == (
        "country",
        "c10_site_uuid",
        "c30_supervisor_area_uuid",
        "c40_chw_id",
    )


def test_the_ddl_is_exactly_the_canonical_table() -> None:
    assert create_table_ddl("p.d.t") == DDL
