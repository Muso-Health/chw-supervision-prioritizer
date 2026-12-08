import pytest

from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month


def test_month_parses_and_prints() -> None:
    assert str(Month.parse("2026-03")) == "2026-03"
    assert Month.parse("2026-03") == Month(2026, 3)


@pytest.mark.parametrize("text", ["2026-13", "2026-3", "26-03", "2026-03-01", "", "abcd-ef"])
def test_month_rejects_other_formats(text: str) -> None:
    with pytest.raises(ValueError):
        Month.parse(text)


def test_month_arithmetic_crosses_years() -> None:
    assert Month(2026, 2).minus(3) == Month(2025, 11)
    assert Month(2026, 2).minus(0) == Month(2026, 2)


def test_window_ends_at_the_month_oldest_first() -> None:
    assert Month(2026, 2).window(3) == (Month(2025, 12), Month(2026, 1), Month(2026, 2))


def test_months_are_ordered() -> None:
    assert Month(2025, 12) < Month(2026, 1)


def placement() -> ChwPlacement:
    return ChwPlacement(
        chw_area_uuid="a1",
        chw_area_name="Area 1",
        cscom_area="CSCOM 1",
        supervisor_area_uuid="s1",
        supervisor_area_name="Supervision 1",
        supervisor_uuid="sup1",
        supervisor_name="Supervisor 1",
        health_area_uuid="h1",
        health_area_name="Health area 1",
        site_uuid="site1",
        site_name="Site 1",
        country="mali",
    )


def test_a_row_answers_its_pool_level() -> None:
    row = ChwMonth(Month(2026, 1), "chw1", "CHW 1", placement(), {"i1": 0.5})

    assert row.level("c10_site_uuid") == "site1"
    assert row.level("c20_health_area_uuid") == "h1"
    assert row.level("c30_supervisor_area_uuid") == "s1"
    assert row.value("i1") == 0.5
    assert row.value("i2") is None
    with pytest.raises(KeyError):
        row.level("c40_chw_id")
