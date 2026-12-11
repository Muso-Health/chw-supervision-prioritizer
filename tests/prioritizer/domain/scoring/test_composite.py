import random

import pytest

from prioritizer.domain.scoring.composite import ComponentScore, compose


def score(criterion: str, n: float | None, weight: float = 1.0) -> ComponentScore:
    return ComponentScore(
        criterion=criterion, indicator_id=f"ind-{criterion}", slot="i1", weight=weight, n=n
    )


def test_equal_weights_average_the_components() -> None:
    result = compose([score("a", 0.2), score("b", 0.6), score("c", 1.0)])

    assert result.score == pytest.approx(0.6)
    assert [c.weight for c in result.contributions] == pytest.approx([1 / 3] * 3)


def test_weights_are_renormalized_to_sum_to_one() -> None:
    result = compose([score("a", 1.0, weight=3), score("b", 0.0, weight=1)])

    assert result.score == pytest.approx(0.75)
    assert sum(c.weight for c in result.contributions) == pytest.approx(1.0)


def test_contributions_are_sorted_desc_and_sum_to_the_score() -> None:
    result = compose([score("a", 0.1), score("b", 0.9), score("c", 0.5)])

    assert [c.criterion for c in result.contributions] == ["b", "c", "a"]
    assert sum(c.contribution for c in result.contributions) == result.score


def test_each_contribution_is_weight_times_n() -> None:
    result = compose([score("a", 0.4, weight=2), score("b", 0.8, weight=1)])

    for c in result.contributions:
        assert c.contribution == pytest.approx(c.weight * c.n)
        assert c.indicator_id == f"ind-{c.criterion}"


def test_absent_components_are_dropped_and_reported() -> None:
    result = compose([score("a", 0.4), score("b", None), score("c", 0.8)])

    assert [c.criterion for c in result.contributions] == ["c", "a"]
    assert result.absent_criteria == ("b",)
    assert result.score == pytest.approx(0.6)


def test_excluded_components_are_dropped_but_not_absent() -> None:
    result = compose([score("a", 0.4), score("b", 1.0), score("c", None)], excluded={"b"})

    assert [c.criterion for c in result.contributions] == ["a"]
    assert result.absent_criteria == ("c",)
    assert result.score == pytest.approx(0.4)
    assert result.contributions[0].weight == 1.0


def test_nothing_present_scores_zero_with_no_contribution() -> None:
    result = compose([score("a", None), score("b", None)])

    assert result.score == 0.0
    assert result.contributions == ()
    assert result.absent_criteria == ("a", "b")


def test_ties_are_ordered_by_criterion() -> None:
    result = compose([score("b", 0.5), score("a", 0.5)])

    assert [c.criterion for c in result.contributions] == ["a", "b"]


def test_breakdown_is_carried_to_the_contribution() -> None:
    component = ComponentScore("a", "ind-a", "i5", 1.0, 0.3, breakdown={"severity": 0.6})

    assert compose([component]).contributions[0].breakdown == {"severity": 0.6}


def test_invariants_hold_for_random_inputs() -> None:
    rng = random.Random(42)
    for _ in range(300):
        components = [
            score(f"c{i}", None if rng.random() < 0.2 else rng.random(), rng.uniform(0.1, 5))
            for i in range(rng.randint(1, 12))
        ]
        excluded = {c.criterion for c in components if rng.random() < 0.15}
        result = compose(components, excluded)

        assert 0.0 <= result.score <= 1.0
        assert sum(c.contribution for c in result.contributions) == result.score
        contributions = [c.contribution for c in result.contributions]
        assert contributions == sorted(contributions, reverse=True)
        if result.contributions:
            assert sum(c.weight for c in result.contributions) == pytest.approx(1.0)
        present = {c.criterion for c in result.contributions}
        assert not present & excluded
        assert not set(result.absent_criteria) & excluded


def test_all_ones_never_exceed_one() -> None:
    result = compose([score(f"c{i}", 1.0, weight=0.1 * (i + 1)) for i in range(7)])

    assert result.score <= 1.0
    assert sum(c.contribution for c in result.contributions) == result.score


def test_a_zero_weight_component_is_listed_but_contributes_nothing() -> None:
    with_zero = compose([score("a", 0.2), score("b", 0.6), score("z", 1.0, weight=0)])
    without = compose([score("a", 0.2), score("b", 0.6)])

    assert with_zero.score == pytest.approx(without.score)
    zero = next(c for c in with_zero.contributions if c.criterion == "z")
    assert (zero.weight, zero.contribution, zero.n) == (0, 0, 1.0)
    assert sum(c.weight for c in with_zero.contributions) == pytest.approx(1.0)
    assert with_zero.absent_criteria == ()


def test_only_zero_weight_components_present_score_zero() -> None:
    result = compose([score("a", 0.7, weight=0), score("b", None)])

    assert result.score == 0
    assert [(c.criterion, c.weight, c.contribution) for c in result.contributions] == [("a", 0, 0)]
    assert result.absent_criteria == ("b",)
