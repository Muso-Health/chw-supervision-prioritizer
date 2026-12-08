from collections import defaultdict

from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.synthetic import generate_rows

END = Month(2026, 11)


def test_is_deterministic_for_a_seed() -> None:
    assert generate_rows(seed=7, end=END) == generate_rows(seed=7, end=END)
    assert generate_rows(seed=7, end=END) != generate_rows(seed=8, end=END)


def test_covers_several_sites_areas_and_months() -> None:
    rows = generate_rows(seed=7, end=END, months=6)

    sites = {r.placement.site_uuid for r in rows}
    areas = {r.placement.supervisor_area_uuid for r in rows}
    months = {r.month for r in rows}
    assert len(sites) >= 3
    assert len(areas) >= 6
    assert months == set(END.window(6))


def test_each_chw_keeps_one_placement() -> None:
    placements = defaultdict(set)
    for row in generate_rows(seed=7, end=END):
        placements[row.chw_id].add(row.placement)
    assert all(len(p) == 1 for p in placements.values())


def test_some_chws_have_a_short_history() -> None:
    months = defaultdict(set)
    for row in generate_rows(seed=7, end=END, months=6):
        months[row.chw_id].add(row.month)
    assert any(len(m) < 3 for m in months.values())
    assert any(len(m) == 6 for m in months.values())


def test_values_are_plausible() -> None:
    rows = generate_rows(seed=7, end=END)
    rates = [r.value("i1") for r in rows]
    exams = [v for r in rows if (v := r.value("i5")) is not None]
    assert all(v is not None and 0 <= v <= 1 for v in rates)
    assert all(0 <= v <= 20 for v in exams)
    assert any(v < 14 for v in exams)
    assert any(v >= 14 for v in exams)
    assert any(r.value("i7") is None for r in rows)
    assert any(r.value("i9") == 0 for r in rows)
    assert all(r.value(f"i{n}") is not None for r in rows for n in (2, 3, 4, 10, 11, 12))


def test_each_site_belongs_to_one_country_with_a_mix_of_mali_and_rci() -> None:
    countries: dict[str | None, set[str]] = defaultdict(set)
    for row in generate_rows(seed=7, end=END):
        countries[row.placement.site_uuid].add(row.placement.country)

    assert all(len(c) == 1 for c in countries.values())
    assert set().union(*countries.values()) == {"mali", "rci"}


def test_the_countries_can_be_chosen() -> None:
    rows = generate_rows(seed=7, end=END, countries=("mali",))

    assert {r.placement.country for r in rows} == {"mali"}
