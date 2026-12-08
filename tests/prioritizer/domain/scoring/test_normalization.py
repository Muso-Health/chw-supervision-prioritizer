import random

import pytest

from prioritizer.domain.config import Normalization
from prioritizer.domain.scoring.normalization import direct, normalize, percentile_rank


def test_percentile_rank_spans_zero_to_one() -> None:
    pool = [10.0, 20.0, 30.0, 40.0, 50.0]

    assert percentile_rank(10.0, pool) == 0.0
    assert percentile_rank(30.0, pool) == 0.5
    assert percentile_rank(50.0, pool) == 1.0


def test_ties_share_the_mid_rank() -> None:
    pool = [1.0, 2.0, 2.0, 3.0]

    assert percentile_rank(2.0, pool) == pytest.approx(0.5)


def test_a_pool_of_one_or_of_equals_is_neutral() -> None:
    assert percentile_rank(7.0, [7.0]) == 0.5
    assert percentile_rank(7.0, [7.0, 7.0, 7.0]) == 0.5


def test_percentile_rank_is_monotonic_and_bounded() -> None:
    rng = random.Random(1)
    for _ in range(50):
        pool = [rng.uniform(-5, 5) for _ in range(rng.randint(2, 30))]
        ranks = [percentile_rank(v, pool) for v in sorted(pool)]
        assert all(0.0 <= r <= 1.0 for r in ranks)
        assert ranks == sorted(ranks)


def test_direct_keeps_values_in_unit_range() -> None:
    assert direct(0.3) == 0.3
    assert direct(-0.2) == 0.0
    assert direct(1.7) == 1.0


def test_normalize_percentile_orients_higher_as_more_need_by_default() -> None:
    raws = {"a": 1.0, "b": 2.0, "c": 3.0}

    assert normalize(raws, Normalization.PERCENTILE) == {"a": 0.0, "b": 0.5, "c": 1.0}


def test_normalize_percentile_flips_when_lower_is_need() -> None:
    raws = {"a": 1.0, "b": 2.0, "c": 3.0}

    assert normalize(raws, Normalization.PERCENTILE, "lower_is_need") == {
        "a": 1.0,
        "b": 0.5,
        "c": 0.0,
    }


def test_normalize_ranks_only_present_values_and_keeps_absent_ones_absent() -> None:
    raws = {"a": 1.0, "b": None, "c": 3.0}

    assert normalize(raws, Normalization.PERCENTILE) == {"a": 0.0, "b": None, "c": 1.0}


def test_normalize_direct_uses_values_as_is_or_flipped() -> None:
    raws = {"a": 0.2, "b": None, "c": 1.4}

    assert normalize(raws, Normalization.DIRECT) == {"a": 0.2, "b": None, "c": 1.0}
    assert normalize(raws, Normalization.DIRECT, "lower_is_need") == {
        "a": 0.8,
        "b": None,
        "c": 0.0,
    }
