from collections.abc import Sequence
from dataclasses import dataclass

MONTH_WEIGHT = 0.7
AVERAGE_WEIGHT = 0.3


@dataclass(frozen=True, slots=True)
class ObjectiveNeed:
    n: float
    g_month: float
    g_avg_3m: float


def _ratio(score: float, max_score: float) -> float:
    return min(1.0, max(0.0, score / max_score))


def objective_need(
    month_score: float | None, last_three: Sequence[float | None], *, max_score: float
) -> ObjectiveNeed:
    """n = 1 - (0.7 * g_month + 0.3 * g_avg_3m), g = score / max. A missing month counts as 0;
    the 3-month average (the month and the two before) covers the months that exist."""
    g_month = 0.0 if month_score is None else _ratio(month_score, max_score)
    existing = [_ratio(s, max_score) for s in last_three if s is not None]
    g_avg = sum(existing) / len(existing) if existing else 0.0
    return ObjectiveNeed(
        n=1.0 - (MONTH_WEIGHT * g_month + AVERAGE_WEIGHT * g_avg), g_month=g_month, g_avg_3m=g_avg
    )
