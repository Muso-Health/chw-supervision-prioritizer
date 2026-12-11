from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class ComponentScore:
    criterion: str
    indicator_id: str
    slot: str
    weight: float
    n: float | None
    breakdown: Mapping[str, float] | None = None


@dataclass(frozen=True, slots=True)
class Contribution:
    criterion: str
    indicator_id: str
    slot: str
    n: float
    weight: float
    contribution: float
    breakdown: Mapping[str, float] | None = None


@dataclass(frozen=True, slots=True)
class CompositeScore:
    score: float
    contributions: tuple[Contribution, ...]
    absent_criteria: tuple[str, ...]


def compose(scores: Sequence[ComponentScore], excluded: Collection[str] = ()) -> CompositeScore:
    """score = sum(weight_i * n_i) over the active components, the weights renormalized over the
    present ones. Excluded components are dropped for everyone; absent ones (n is None) are
    dropped and reported. A zero-weight component is listed with weight and contribution 0;
    when every present weight is 0 the score is 0."""
    active = [s for s in scores if s.criterion not in excluded]
    present = [s for s in active if s.n is not None]
    absent = tuple(s.criterion for s in active if s.n is None)
    total = sum(s.weight for s in present) or 1.0
    contributions = sorted(
        (
            Contribution(
                criterion=s.criterion,
                indicator_id=s.indicator_id,
                slot=s.slot,
                n=s.n,
                weight=s.weight / total,
                contribution=s.weight / total * s.n,
                breakdown=s.breakdown,
            )
            for s in present
            if s.n is not None
        ),
        key=lambda c: (-c.contribution, c.criterion),
    )
    score = sum(c.contribution for c in contributions)
    if score > 1.0:
        top = contributions[0]
        contributions[0] = replace(top, contribution=top.contribution - (score - 1.0))
        score = sum(c.contribution for c in contributions)
    return CompositeScore(score=score, contributions=tuple(contributions), absent_criteria=absent)
