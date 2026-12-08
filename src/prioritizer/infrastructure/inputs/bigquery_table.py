"""The canonical inputs fact table: one row per month x c40_chw, columns in this order."""

from dataclasses import dataclass

from prioritizer.domain.config import SLOTS


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: str
    mode: str = "NULLABLE"


def _string(name: str) -> Column:
    return Column(name, "STRING")


SCHEMA: tuple[Column, ...] = (
    Column("month", "DATE", "REQUIRED"),
    _string("c40_chw_area_uuid"),
    _string("c40_chw_area_name"),
    _string("cscom_area"),
    Column("c40_chw_id", "STRING", "REQUIRED"),
    _string("c40_chw_name"),
    _string("c30_supervisor_area_uuid"),
    _string("c30_supervisor_area_name"),
    _string("c30_supervisor_uuid"),
    _string("c30_supervisor_name"),
    _string("c20_health_area_uuid"),
    _string("c20_health_area_name"),
    _string("c10_site_uuid"),
    _string("c10_site_name"),
    Column("country", "STRING", "REQUIRED"),
    Column("definition_created_at", "TIMESTAMP", "REQUIRED"),
    *(Column(slot, "FLOAT64") for slot in SLOTS),
    Column("computed_at", "TIMESTAMP", "REQUIRED"),
)
PARTITION_FIELD = "month"
CLUSTERING_FIELDS = ("country", "c10_site_uuid", "c30_supervisor_area_uuid", "c40_chw_id")


def create_table_ddl(table_id: str) -> str:
    columns = ",\n".join(
        f"  {c.name} {c.type}{' NOT NULL' if c.mode == 'REQUIRED' else ''}" for c in SCHEMA
    )
    return (
        f"CREATE TABLE IF NOT EXISTS `{table_id}` (\n{columns}\n)\n"
        f"PARTITION BY {PARTITION_FIELD}\n"
        f"CLUSTER BY {', '.join(CLUSTERING_FIELDS)};\n"
    )
