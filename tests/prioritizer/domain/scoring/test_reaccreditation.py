from typing import TypedDict

import pytest

from prioritizer.domain.scoring.reaccreditation import decay, reaccreditation_need, severity


class Scale(TypedDict):
    pass_threshold: float
    min_score: float
    max_score: float


SCALE = Scale(pass_threshold=60.0, min_score=0.0, max_score=100.0)


def test_a_fail_lands_in_the_upper_band_anchored_at_threshold_and_minimum() -> None:
    assert severity(0.0, **SCALE) == pytest.approx(1.0)
    assert severity(30.0, **SCALE) == pytest.approx(0.8)
    assert severity(59.999, **SCALE) == pytest.approx(0.6, abs=1e-4)


def test_a_pass_lands_in_the_lower_band_anchored_at_threshold_and_maximum() -> None:
    assert severity(60.0, **SCALE) == pytest.approx(0.4)
    assert severity(80.0, **SCALE) == pytest.approx(0.2)
    assert severity(100.0, **SCALE) == pytest.approx(0.0)


def test_the_gap_separates_pass_from_fail() -> None:
    passes = [severity(s, **SCALE) for s in range(60, 101)]
    fails = [severity(s, **SCALE) for s in range(0, 60)]

    assert max(passes) <= 0.4 < 0.6 <= min(fails)


def test_severity_never_rises_with_the_score() -> None:
    values = [severity(s / 2, **SCALE) for s in range(0, 201)]

    assert values == sorted(values, reverse=True)


def test_scores_outside_the_scale_are_clamped() -> None:
    assert severity(-5.0, **SCALE) == pytest.approx(1.0)
    assert severity(120.0, **SCALE) == pytest.approx(0.0)


def test_a_custom_gap_moves_the_bands() -> None:
    assert severity(60.0, **SCALE, gap=(0.3, 0.7)) == pytest.approx(0.3)
    assert severity(0.0, **SCALE, gap=(0.3, 0.7)) == pytest.approx(1.0)
    assert severity(59.999, **SCALE, gap=(0.3, 0.7)) == pytest.approx(0.7, abs=1e-4)


def test_a_threshold_at_the_maximum_makes_a_pass_harmless() -> None:
    assert severity(100.0, pass_threshold=100.0, min_score=0.0, max_score=100.0) == 0.0


def test_decay_halves_every_half_life() -> None:
    assert decay(0, 3) == 1.0
    assert decay(3, 3) == pytest.approx(0.5)
    assert decay(6, 3) == pytest.approx(0.25)


def test_need_is_severity_times_decay() -> None:
    need = reaccreditation_need(30.0, 3.0, half_life_months=3.0, **SCALE)

    assert need is not None
    assert need.severity == pytest.approx(0.8)
    assert need.decay == pytest.approx(0.5)
    assert need.n == pytest.approx(0.4)


def test_no_exam_or_no_exam_date_is_absent() -> None:
    assert reaccreditation_need(None, 3.0, half_life_months=3.0, **SCALE) is None
    assert reaccreditation_need(50.0, None, half_life_months=3.0, **SCALE) is None
