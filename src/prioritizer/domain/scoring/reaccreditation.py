from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReaccreditationNeed:
    n: float
    severity: float
    decay: float


def severity(
    score: float,
    *,
    pass_threshold: float,
    min_score: float,
    max_score: float,
    gap: tuple[float, float] = (0.4, 0.6),
) -> float:
    """A fail maps into [gap_high, 1] (1 at min_score), a pass into [0, gap_low] (gap_low at the
    threshold, 0 at max_score); nothing lands inside the gap."""
    low, high = gap
    score = min(max_score, max(min_score, score))
    if score < pass_threshold:
        return high + (1.0 - high) * ((pass_threshold - score) / (pass_threshold - min_score))
    if max_score == pass_threshold:
        return 0.0
    return low * ((max_score - score) / (max_score - pass_threshold))


def decay(months_since_exam: float, half_life_months: float) -> float:
    return float(0.5 ** (months_since_exam / half_life_months))


def reaccreditation_need(
    score: float | None,
    months_since_exam: float | None,
    *,
    pass_threshold: float,
    min_score: float,
    max_score: float,
    half_life_months: float,
    gap: tuple[float, float] = (0.4, 0.6),
) -> ReaccreditationNeed | None:
    """n = severity * 0.5^(months / H); None without an exam score or its date."""
    if score is None or months_since_exam is None:
        return None
    s = severity(
        score, pass_threshold=pass_threshold, min_score=min_score, max_score=max_score, gap=gap
    )
    d = decay(max(0.0, months_since_exam), half_life_months)
    return ReaccreditationNeed(n=s * d, severity=s, decay=d)
