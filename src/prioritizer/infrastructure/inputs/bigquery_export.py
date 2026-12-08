"""Loads fact-table records into BigQuery behind the `Warehouse` port: the seed script's
export. Datasets and tables are created when missing; an existing table must already have
the canonical schema."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from prioritizer.infrastructure.inputs.bigquery_table import (
    CLUSTERING_FIELDS,
    PARTITION_FIELD,
    SCHEMA,
    Column,
)

_LEGACY_TYPES = {"FLOAT": "FLOAT64", "INTEGER": "INT64", "BOOLEAN": "BOOL"}


class SchemaMismatch(Exception):
    pass


class Warehouse(Protocol):
    def ensure_dataset(self, dataset_id: str, *, location: str) -> bool:
        """Creates the dataset when missing; True when it did."""
        ...

    def ensure_table(
        self,
        table_id: str,
        schema: Sequence[Column],
        *,
        partition_field: str,
        clustering: Sequence[str],
    ) -> bool:
        """Creates the table when missing; True when it did."""
        ...

    def table_schema(self, table_id: str) -> list[Column]: ...

    def load(self, table_id: str, records: Sequence[Mapping[str, Any]], *, replace: bool) -> int:
        """Appends (or, with replace, overwrites) and returns the rows loaded."""
        ...


@dataclass(frozen=True, slots=True)
class TableRef:
    project: str
    dataset: str
    table: str

    @property
    def dataset_id(self) -> str:
        return f"{self.project}.{self.dataset}"

    @property
    def table_id(self) -> str:
        return f"{self.dataset_id}.{self.table}"


@dataclass(frozen=True, slots=True)
class ExportResult:
    table_id: str
    dataset_created: bool
    table_created: bool
    rows_loaded: int


def schema_mismatches(expected: Sequence[Column], actual: Sequence[Column]) -> list[str]:
    def canonical(c: Column) -> tuple[str, str, str]:
        return (c.name, _LEGACY_TYPES.get(c.type, c.type), c.mode or "NULLABLE")

    want, have = [canonical(c) for c in expected], [canonical(c) for c in actual]
    pairs = zip(want, have, strict=False)
    problems = [f"{w[0]}: expected {w[1:]}, found {h[1:]}" for w, h in pairs if w != h]
    problems += [f"{w[0]}: missing" for w in want[len(have) :]]
    problems += [f"{h[0]}: unexpected" for h in have[len(want) :]]
    return problems


def export_records(
    warehouse: Warehouse,
    ref: TableRef,
    records: Sequence[Mapping[str, Any]],
    *,
    location: str,
    replace: bool = False,
) -> ExportResult:
    columns = [c.name for c in SCHEMA]
    for record in records:
        if list(record) != columns:
            missing = sorted(set(columns) - set(record)) or ["column order"]
            raise SchemaMismatch(f"record does not match the table: {', '.join(missing)}")
    dataset_created = warehouse.ensure_dataset(ref.dataset_id, location=location)
    table_created = warehouse.ensure_table(
        ref.table_id, SCHEMA, partition_field=PARTITION_FIELD, clustering=CLUSTERING_FIELDS
    )
    problems = schema_mismatches(SCHEMA, warehouse.table_schema(ref.table_id))
    if problems:
        raise SchemaMismatch(f"{ref.table_id} has another schema: {'; '.join(problems)}")
    loaded = warehouse.load(ref.table_id, records, replace=replace)
    return ExportResult(ref.table_id, dataset_created, table_created, loaded)


@dataclass
class FakeTable:
    schema: tuple[Column, ...]
    partition_field: str
    clustering: tuple[str, ...]
    rows: list[Mapping[str, Any]] = field(default_factory=list)


class FakeWarehouse:
    """In-memory `Warehouse` for tests and dry local runs."""

    def __init__(self) -> None:
        self.datasets: dict[str, str] = {}
        self.tables: dict[str, FakeTable] = {}

    def ensure_dataset(self, dataset_id: str, *, location: str) -> bool:
        if dataset_id in self.datasets:
            return False
        self.datasets[dataset_id] = location
        return True

    def ensure_table(
        self,
        table_id: str,
        schema: Sequence[Column],
        *,
        partition_field: str,
        clustering: Sequence[str],
    ) -> bool:
        if table_id in self.tables:
            return False
        dataset_id = table_id.rsplit(".", 1)[0]
        if dataset_id not in self.datasets:
            raise LookupError(f"dataset {dataset_id} does not exist")
        self.tables[table_id] = FakeTable(tuple(schema), partition_field, tuple(clustering))
        return True

    def table_schema(self, table_id: str) -> list[Column]:
        return list(self.tables[table_id].schema)

    def load(self, table_id: str, records: Sequence[Mapping[str, Any]], *, replace: bool) -> int:
        table = self.tables[table_id]
        if replace:
            table.rows.clear()
        table.rows.extend(records)
        return len(records)


class GoogleBigQueryWarehouse:
    """The real `Warehouse`; needs the `bigquery` extra and application default credentials."""

    def __init__(self, project: str) -> None:
        from google.cloud import bigquery

        self._bigquery = bigquery
        self._client = bigquery.Client(project=project)

    def ensure_dataset(self, dataset_id: str, *, location: str) -> bool:
        from google.api_core.exceptions import NotFound

        try:
            self._client.get_dataset(dataset_id)
            return False
        except NotFound:
            dataset = self._bigquery.Dataset(dataset_id)
            dataset.location = location
            self._client.create_dataset(dataset)
            return True

    def ensure_table(
        self,
        table_id: str,
        schema: Sequence[Column],
        *,
        partition_field: str,
        clustering: Sequence[str],
    ) -> bool:
        from google.api_core.exceptions import NotFound

        bq = self._bigquery
        try:
            self._client.get_table(table_id)
            return False
        except NotFound:
            table = bq.Table(table_id, schema=self._fields(schema))
            table.time_partitioning = bq.TimePartitioning(
                type_=bq.TimePartitioningType.DAY, field=partition_field
            )
            table.clustering_fields = list(clustering)
            self._client.create_table(table)
            return True

    def table_schema(self, table_id: str) -> list[Column]:
        return [
            Column(f.name, f.field_type, f.mode) for f in self._client.get_table(table_id).schema
        ]

    def load(self, table_id: str, records: Sequence[Mapping[str, Any]], *, replace: bool) -> int:
        bq = self._bigquery
        config = bq.LoadJobConfig(
            schema=self._fields(SCHEMA),
            source_format=bq.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=(
                bq.WriteDisposition.WRITE_TRUNCATE if replace else bq.WriteDisposition.WRITE_APPEND
            ),
        )
        job = self._client.load_table_from_json(
            [dict(r) for r in records], table_id, job_config=config
        )
        job.result()
        return int(job.output_rows or 0)

    def _fields(self, schema: Sequence[Column]) -> list[Any]:
        return [self._bigquery.SchemaField(c.name, c.type, mode=c.mode) for c in schema]
