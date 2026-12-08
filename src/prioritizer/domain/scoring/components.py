from collections.abc import Mapping
from dataclasses import dataclass

from prioritizer.domain.config import (
    ComponentSpec,
    FeedbackParams,
    IdentityParams,
    ObjectiveParams,
    ReaccreditationParams,
)
from prioritizer.domain.inputs import ChwMonth, Month
from prioritizer.domain.scoring.feedback import pool_prior, smoothed_negativity
from prioritizer.domain.scoring.normalization import normalize
from prioritizer.domain.scoring.objective import objective_need
from prioritizer.domain.scoring.reaccreditation import reaccreditation_need

History = Mapping[Month, ChwMonth]


@dataclass(frozen=True, slots=True)
class ComponentValue:
    n: float | None
    breakdown: Mapping[str, float] | None = None


@dataclass(frozen=True, slots=True)
class _Raw:
    value: float | None
    breakdown: Mapping[str, float] | None = None


def _raw(spec: ComponentSpec, history: History, month: Month, prior: float) -> _Raw:
    row = history.get(month)
    if row is None:
        return _Raw(None)
    t = spec.transform
    if isinstance(t, IdentityParams):
        return _Raw(row.value(spec.slot))
    if isinstance(t, ReaccreditationParams):
        score, months = row.value(spec.slot), row.value(t.months_since_slot)
        need = reaccreditation_need(
            score,
            months,
            pass_threshold=t.pass_threshold,
            min_score=t.min_score,
            max_score=t.max_score,
            half_life_months=t.half_life_months,
            gap=t.gap,
        )
        if need is None or score is None or months is None:
            return _Raw(None)
        return _Raw(
            need.n,
            {
                "score": score,
                "months_since_exam": months,
                "severity": need.severity,
                "decay": need.decay,
            },
        )
    if isinstance(t, ObjectiveParams):
        last_three = [
            r.value(spec.slot) if (r := history.get(m)) is not None else None
            for m in month.window(3)
        ]
        objective = objective_need(row.value(spec.slot), last_three, max_score=t.max_score)
        return _Raw(objective.n, {"g_month": objective.g_month, "g_avg_3m": objective.g_avg_3m})
    x = smoothed_negativity(
        row.value(spec.slot), row.value(t.confidence_slot), alpha=t.alpha, prior=prior
    )
    return _Raw(x, None if x is None else {"smoothed_negativity": x, "prior": prior})


def component_ns(
    spec: ComponentSpec, histories: Mapping[str, History], month: Month
) -> dict[str, ComponentValue]:
    """n per CHW of the pool for one component in one month: the transform's raw value,
    normalized among the CHWs of the pool that have it that month."""
    prior = 0.0
    t = spec.transform
    if isinstance(t, FeedbackParams):
        prior = (
            t.prior
            if t.prior is not None
            else pool_prior(
                (r.value(spec.slot), r.value(t.confidence_slot))
                for h in histories.values()
                if (r := h.get(month)) is not None
            )
        )
    raws = {chw: _raw(spec, history, month, prior) for chw, history in histories.items()}
    ns = normalize({chw: r.value for chw, r in raws.items()}, spec.normalization, spec.direction)
    return {chw: ComponentValue(ns[chw], raws[chw].breakdown) for chw in raws}
