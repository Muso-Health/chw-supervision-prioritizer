import pytest

from prioritizer.domain.scoring.feedback import (
    pool_prior,
    smoothed_negativity,
    smoothed_negativity_of_comments,
)


def test_smooths_toward_the_prior() -> None:
    x = smoothed_negativity(weighted_negative=2.0, confidence=2.0, alpha=4.0, prior=0.25)

    assert x == pytest.approx((2.0 + 4 * 0.25) / (2.0 + 4))


def test_more_evidence_pulls_away_from_the_prior() -> None:
    few = smoothed_negativity(1.0, 1.0, alpha=4.0, prior=0.2)
    many = smoothed_negativity(50.0, 50.0, alpha=4.0, prior=0.2)

    assert few is not None and many is not None
    assert 0.2 < few < many < 1.0


def test_zero_on_topic_comments_is_absent() -> None:
    assert smoothed_negativity(0.0, 0.0, alpha=4.0, prior=0.3) is None
    assert smoothed_negativity(None, None, alpha=4.0, prior=0.3) is None


def test_the_comment_form_sums_confidence_weighted_negativity() -> None:
    comments = [(0.9, 1.0), (0.5, 0.0), (0.6, 1.0)]

    x = smoothed_negativity_of_comments(comments, alpha=4.0, prior=0.5)

    assert x == pytest.approx((0.9 + 0.6 + 4 * 0.5) / (2.0 + 4))
    assert smoothed_negativity_of_comments([], alpha=4.0, prior=0.5) is None


def test_the_pool_prior_is_the_pooled_rate_or_one_half() -> None:
    assert pool_prior([(1.0, 4.0), (3.0, 4.0), (None, None)]) == pytest.approx(0.5)
    assert pool_prior([(1.0, 10.0), (1.0, 10.0)]) == pytest.approx(0.1)
    assert pool_prior([(0.0, 0.0)]) == 0.5
