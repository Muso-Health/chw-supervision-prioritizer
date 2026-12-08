from collections.abc import Mapping, Sequence

from prioritizer.domain.config import Normalization


def percentile_rank(value: float, pool: Sequence[float]) -> float:
    """Mid-rank of `value` in `pool`, scaled to [0, 1]: the lowest is 0, the highest 1, ties
    share their average rank, a pool without spread is neutral (0.5)."""
    less = sum(1 for v in pool if v < value)
    equal = sum(1 for v in pool if v == value)
    if len(pool) <= 1 or equal == len(pool):
        return 0.5
    return (less + 0.5 * (equal - 1)) / (len(pool) - 1)


def direct(value: float) -> float:
    return min(1.0, max(0.0, value))


def normalize(
    raws: Mapping[str, float | None],
    normalization: Normalization,
    direction: str = "higher_is_need",
) -> dict[str, float | None]:
    """n per CHW, higher = more need. Absent raws stay absent and stay out of the pool."""
    pool = [v for v in raws.values() if v is not None]
    flip = direction == "lower_is_need"
    result: dict[str, float | None] = {}
    for chw, raw in raws.items():
        if raw is None:
            result[chw] = None
            continue
        n = percentile_rank(raw, pool) if normalization is Normalization.PERCENTILE else direct(raw)
        result[chw] = 1.0 - n if flip else n
    return result
