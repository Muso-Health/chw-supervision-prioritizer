from collections.abc import Iterable

NEUTRAL_PRIOR = 0.5


def smoothed_negativity(
    weighted_negative: float | None, confidence: float | None, *, alpha: float, prior: float
) -> float | None:
    """x = (sum(conf * neg) + alpha * p0) / (sum(conf) + alpha); None without on-topic
    comments (no confidence mass)."""
    if confidence is None or confidence <= 0:
        return None
    return ((weighted_negative or 0.0) + alpha * prior) / (confidence + alpha)


def smoothed_negativity_of_comments(
    comments: Iterable[tuple[float, float]], *, alpha: float, prior: float
) -> float | None:
    """The same from (confidence, negativity) per on-topic comment."""
    pairs = list(comments)
    return smoothed_negativity(
        sum(conf * neg for conf, neg in pairs),
        sum(conf for conf, _ in pairs),
        alpha=alpha,
        prior=prior,
    )


def pool_prior(pairs: Iterable[tuple[float | None, float | None]]) -> float:
    """The pooled negativity rate of (weighted negative, confidence) pairs; 0.5 without mass."""
    present = [(wn or 0.0, c) for wn, c in pairs if c is not None and c > 0]
    mass = sum(c for _, c in present)
    if mass <= 0:
        return NEUTRAL_PRIOR
    return sum(wn for wn, _ in present) / mass
