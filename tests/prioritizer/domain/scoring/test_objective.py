import pytest

from prioritizer.domain.scoring.objective import objective_need


def test_combines_the_month_and_the_three_month_average() -> None:
    need = objective_need(10.0, [20.0, 10.0, 10.0], max_score=20.0)

    assert need.g_month == pytest.approx(0.5)
    assert need.g_avg_3m == pytest.approx(2 / 3)
    assert need.n == pytest.approx(1 - (0.7 * 0.5 + 0.3 * 2 / 3))


def test_a_missing_month_counts_as_zero() -> None:
    need = objective_need(None, [20.0, 20.0, None], max_score=20.0)

    assert need.g_month == 0.0
    assert need.g_avg_3m == pytest.approx(1.0)
    assert need.n == pytest.approx(0.7)


def test_the_average_uses_existing_months_only() -> None:
    need = objective_need(16.0, [None, None, 16.0], max_score=20.0)

    assert need.g_avg_3m == pytest.approx(0.8)
    assert need.n == pytest.approx(0.2)


def test_nothing_at_all_is_full_need() -> None:
    assert objective_need(None, [None, None, None], max_score=20.0).n == 1.0


def test_perfect_scores_are_no_need_and_scores_are_clamped() -> None:
    assert objective_need(20.0, [20.0, 20.0, 20.0], max_score=20.0).n == pytest.approx(0.0)
    assert objective_need(25.0, [25.0], max_score=20.0).n == pytest.approx(0.0)
