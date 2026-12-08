from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

from prioritizer.application.errors import InputsUnavailable
from prioritizer.domain.config import SLOTS
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month

COLUMNS = (
    "month",
    "c40_chw_area_uuid",
    "c40_chw_area_name",
    "cscom_area",
    "c40_chw_id",
    "c40_chw_name",
    "c30_supervisor_area_uuid",
    "c30_supervisor_area_name",
    "c30_supervisor_uuid",
    "c30_supervisor_name",
    "c20_health_area_uuid",
    "c20_health_area_name",
    "c10_site_uuid",
    "c10_site_name",
    "country",
    "definition_created_at",
    *SLOTS,
    "computed_at",
)


def _required(record: Mapping[str, Any], column: str) -> Any:
    raw = record.get(column)
    if raw is None:
        raise ValueError(f"{column}: missing")
    return raw


def _month(raw: Any) -> Month:
    if isinstance(raw, date):
        return Month(raw.year, raw.month)
    return Month.parse(str(raw)[:7])


def _optional(raw: Any) -> str | None:
    return None if raw is None else str(raw)


def _number(slot: str, raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{slot}: not a number: {raw!r}") from exc


NOT_NULL = ("month", "country", "c40_chw_id", "definition_created_at", "computed_at")


def row_from_record(record: Mapping[str, Any]) -> ChwMonth:
    """A row of the fact table. A null NOT NULL column is a pipeline error: ValueError names it.
    Every other column may be null and is carried as None."""
    for column in NOT_NULL:
        _required(record, column)
    return ChwMonth(
        month=_month(_required(record, "month")),
        chw_id=str(_required(record, "c40_chw_id")),
        chw_name=_optional(record.get("c40_chw_name")),
        placement=ChwPlacement(
            chw_area_uuid=_optional(record.get("c40_chw_area_uuid")),
            chw_area_name=_optional(record.get("c40_chw_area_name")),
            cscom_area=_optional(record.get("cscom_area")),
            supervisor_area_uuid=_optional(record.get("c30_supervisor_area_uuid")),
            supervisor_area_name=_optional(record.get("c30_supervisor_area_name")),
            supervisor_uuid=_optional(record.get("c30_supervisor_uuid")),
            supervisor_name=_optional(record.get("c30_supervisor_name")),
            health_area_uuid=_optional(record.get("c20_health_area_uuid")),
            health_area_name=_optional(record.get("c20_health_area_name")),
            site_uuid=_optional(record.get("c10_site_uuid")),
            site_name=_optional(record.get("c10_site_name")),
            country=str(_required(record, "country")),
        ),
        values={slot: _number(slot, record.get(slot)) for slot in SLOTS},
    )


def rows_from_records(records: Iterable[Mapping[str, Any]]) -> list[ChwMonth]:
    """Maps a read; a record breaking a NOT NULL column makes the inputs unavailable."""
    try:
        return [row_from_record(r) for r in records]
    except ValueError as exc:
        raise InputsUnavailable(f"malformed input row: {exc}") from exc


def _timestamp(value: datetime) -> str:
    return value.isoformat(sep=" ")


def record_from_row(
    row: ChwMonth, *, definition_created_at: datetime, computed_at: datetime
) -> dict[str, Any]:
    """Every column of the fact table, in its order; month as a DATE, timestamps with offset."""
    p = row.placement
    return {
        "month": f"{row.month}-01",
        "c40_chw_area_uuid": p.chw_area_uuid,
        "c40_chw_area_name": p.chw_area_name,
        "cscom_area": p.cscom_area,
        "c40_chw_id": row.chw_id,
        "c40_chw_name": row.chw_name,
        "c30_supervisor_area_uuid": p.supervisor_area_uuid,
        "c30_supervisor_area_name": p.supervisor_area_name,
        "c30_supervisor_uuid": p.supervisor_uuid,
        "c30_supervisor_name": p.supervisor_name,
        "c20_health_area_uuid": p.health_area_uuid,
        "c20_health_area_name": p.health_area_name,
        "c10_site_uuid": p.site_uuid,
        "c10_site_name": p.site_name,
        "country": p.country,
        "definition_created_at": _timestamp(definition_created_at),
        **{slot: row.value(slot) for slot in SLOTS},
        "computed_at": _timestamp(computed_at),
    }
