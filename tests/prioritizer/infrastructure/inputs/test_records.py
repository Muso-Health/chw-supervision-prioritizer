from datetime import date
from typing import Any

import pytest

from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.records import record_from_row, row_from_record


def record(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "month": "2026-04",
        "c40_chw_id": "chw1",
        "c40_chw_name": "CHW 1",
        "c40_chw_area_uuid": "a1",
        "c40_chw_area_name": "Area 1",
        "cscom_area": "CSCOM 1",
        "c30_supervisor_area_uuid": "s1",
        "c30_supervisor_area_name": "Supervision 1",
        "c30_supervisor_uuid": "sup1",
        "c30_supervisor_name": "Supervisor 1",
        "c20_health_area_uuid": "h1",
        "c20_health_area_name": "Health area 1",
        "c10_site_uuid": "site1",
        "c10_site_name": "Site 1",
        "definition_created_at": "2026-01-01T00:00:00Z",
        "computed_at": "2026-05-02T00:00:00Z",
    }
    base.update({f"i{n}": float(n) for n in range(1, 17)})
    return base | overrides


def test_maps_a_record_of_the_fact_table() -> None:
    row = row_from_record(record())

    assert row.month == Month(2026, 4)
    assert row.chw_id == "chw1"
    assert row.placement.supervisor_area_uuid == "s1"
    assert row.level("c10_site_uuid") == "site1"
    assert row.value("i16") == 16.0


def test_accepts_a_date_month_and_null_values() -> None:
    row = row_from_record(record(month=date(2026, 4, 1), i3=None, c40_chw_name=None))

    assert row.month == Month(2026, 4)
    assert row.value("i3") is None
    assert row.chw_name is None


def test_rejects_a_non_numeric_value() -> None:
    with pytest.raises(ValueError, match="i2"):
        row_from_record(record(i2="many"))


def test_round_trips_through_a_record() -> None:
    row = row_from_record(record())

    assert row_from_record(record_from_row(row)) == row
