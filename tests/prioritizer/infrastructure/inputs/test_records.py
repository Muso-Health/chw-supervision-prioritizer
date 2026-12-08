from datetime import UTC, date, datetime
from typing import Any

import pytest

from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.records import COLUMNS, record_from_row, row_from_record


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
        "country": "mali",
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


CANONICAL = (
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
    *(f"i{n}" for n in range(1, 17)),
    "computed_at",
)
STAMPS = {
    "definition_created_at": datetime(2026, 1, 1, tzinfo=UTC),
    "computed_at": datetime(2026, 5, 1, 2, tzinfo=UTC),
}


def test_the_columns_follow_the_canonical_order() -> None:
    assert COLUMNS == CANONICAL


def test_carries_the_country() -> None:
    assert row_from_record(record(country="rci")).placement.country == "rci"


NOT_NULL = ("month", "country", "c40_chw_id", "definition_created_at", "computed_at")


@pytest.mark.parametrize("column", NOT_NULL)
def test_rejects_a_null_not_null_column(column: str) -> None:
    with pytest.raises(ValueError, match=column):
        row_from_record(record(**{column: None}))


@pytest.mark.parametrize("column", NOT_NULL)
def test_rejects_a_record_without_a_not_null_column(column: str) -> None:
    incomplete = record()
    del incomplete[column]
    with pytest.raises(ValueError, match=column):
        row_from_record(incomplete)


@pytest.mark.parametrize(
    ("column", "field"),
    [
        ("c10_site_uuid", "site_uuid"),
        ("c20_health_area_uuid", "health_area_uuid"),
        ("c30_supervisor_area_uuid", "supervisor_area_uuid"),
        ("c40_chw_area_uuid", "chw_area_uuid"),
        ("cscom_area", "cscom_area"),
        ("c30_supervisor_name", "supervisor_name"),
    ],
)
def test_carries_a_null_hierarchy_column_as_none(column: str, field: str) -> None:
    assert getattr(row_from_record(record(**{column: None})).placement, field) is None


def test_a_missing_chw_area_stays_missing() -> None:
    assert row_from_record(record(c40_chw_area_uuid=None)).placement.chw_area_uuid is None


def test_round_trips_through_a_record() -> None:
    row = row_from_record(record())

    assert row_from_record(record_from_row(row, **STAMPS)) == row


def test_writes_every_column_in_order_with_a_date_month_and_timestamps() -> None:
    written = record_from_row(row_from_record(record()), **STAMPS)

    assert tuple(written) == CANONICAL
    assert written["month"] == "2026-04-01"
    assert written["country"] == "mali"
    assert written["definition_created_at"] == "2026-01-01 00:00:00+00:00"
    assert written["computed_at"] == "2026-05-01 02:00:00+00:00"
