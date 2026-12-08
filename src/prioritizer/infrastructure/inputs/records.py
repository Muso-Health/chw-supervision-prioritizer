from collections.abc import Mapping
from datetime import date
from typing import Any

from prioritizer.domain.config import SLOTS
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month

COLUMNS = (
    "month",
    "c40_chw_id",
    "c40_chw_name",
    "c40_chw_area_uuid",
    "c40_chw_area_name",
    "cscom_area",
    "c30_supervisor_area_uuid",
    "c30_supervisor_area_name",
    "c30_supervisor_uuid",
    "c30_supervisor_name",
    "c20_health_area_uuid",
    "c20_health_area_name",
    "c10_site_uuid",
    "c10_site_name",
    "definition_created_at",
    *SLOTS,
    "computed_at",
)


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


def row_from_record(record: Mapping[str, Any]) -> ChwMonth:
    return ChwMonth(
        month=_month(record["month"]),
        chw_id=str(record["c40_chw_id"]),
        chw_name=_optional(record.get("c40_chw_name")),
        placement=ChwPlacement(
            chw_area_uuid=str(record["c40_chw_area_uuid"]),
            chw_area_name=_optional(record.get("c40_chw_area_name")),
            cscom_area=_optional(record.get("cscom_area")),
            supervisor_area_uuid=str(record["c30_supervisor_area_uuid"]),
            supervisor_area_name=_optional(record.get("c30_supervisor_area_name")),
            supervisor_uuid=_optional(record.get("c30_supervisor_uuid")),
            supervisor_name=_optional(record.get("c30_supervisor_name")),
            health_area_uuid=str(record["c20_health_area_uuid"]),
            health_area_name=_optional(record.get("c20_health_area_name")),
            site_uuid=str(record["c10_site_uuid"]),
            site_name=_optional(record.get("c10_site_name")),
        ),
        values={slot: _number(slot, record.get(slot)) for slot in SLOTS},
    )


def record_from_row(row: ChwMonth) -> dict[str, Any]:
    p = row.placement
    return {
        "month": str(row.month),
        "c40_chw_id": row.chw_id,
        "c40_chw_name": row.chw_name,
        "c40_chw_area_uuid": p.chw_area_uuid,
        "c40_chw_area_name": p.chw_area_name,
        "cscom_area": p.cscom_area,
        "c30_supervisor_area_uuid": p.supervisor_area_uuid,
        "c30_supervisor_area_name": p.supervisor_area_name,
        "c30_supervisor_uuid": p.supervisor_uuid,
        "c30_supervisor_name": p.supervisor_name,
        "c20_health_area_uuid": p.health_area_uuid,
        "c20_health_area_name": p.health_area_name,
        "c10_site_uuid": p.site_uuid,
        "c10_site_name": p.site_name,
        **{slot: row.value(slot) for slot in SLOTS},
    }
