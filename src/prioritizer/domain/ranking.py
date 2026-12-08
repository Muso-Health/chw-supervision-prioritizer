from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from prioritizer.domain.config import PredictorModel, PredictorSpec, PrioritizerConfig
from prioritizer.domain.forecasting import MIN_HISTORY, build_predictor, forecast
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month
from prioritizer.domain.scoring.components import ComponentValue, component_ns
from prioritizer.domain.scoring.composite import ComponentScore, Contribution, compose

SHORT_HISTORY = "short_history_fallback"
PARTIAL_DATA = "partial_data"
NO_DATA = "no_data"


@dataclass(frozen=True, slots=True)
class RankedChw:
    chw_id: str
    chw_name: str | None
    ranking_unit_id: str
    ranking_unit_name: str | None
    rank: int
    priority_score: float
    flags: tuple[str, ...]
    contributions: tuple[Contribution, ...]
    absent_criteria: tuple[str, ...]
    placement: ChwPlacement


@dataclass(frozen=True, slots=True)
class _Scored:
    row: ChwMonth
    score: float
    flags: tuple[str, ...]
    contributions: tuple[Contribution, ...]
    absent_criteria: tuple[str, ...]


def rank_pool(
    config: PrioritizerConfig,
    rows: Sequence[ChwMonth],
    month: Month,
    predictor_spec: PredictorSpec,
    *,
    excluded: frozenset[str] = frozenset(),
    chw_ids: frozenset[str] | None = None,
) -> tuple[RankedChw, ...]:
    """Predicted priority of every CHW of the pool active in `month`, ranked within its
    supervisor area. Components are normalized per month among the whole pool; each
    component's history is forecast with the predictor, then composed, so contributions stay
    additive. Fewer than 3 months of history: naive."""
    histories: dict[str, dict[Month, ChwMonth]] = defaultdict(dict)
    for r in rows:
        if r.month <= month:
            histories[r.chw_id][r.month] = r
    months = sorted({m for h in histories.values() for m in h})
    active = [c for c in config.components if c.criterion not in excluded]
    ns: dict[str, dict[Month, dict[str, ComponentValue]]] = {
        c.criterion: {m: component_ns(c, histories, m) for m in months} for c in active
    }
    predictor = build_predictor(predictor_spec)
    predicting = predictor_spec.model is not PredictorModel.NAIVE
    scored: list[_Scored] = []
    for chw, history in histories.items():
        current = history.get(month)
        if current is None or (chw_ids is not None and chw not in chw_ids):
            continue
        components: list[ComponentScore] = []
        for c in active:
            observed = ns[c.criterion][month][chw]
            n, breakdown = observed.n, observed.breakdown
            if observed.n is not None and predicting:
                series = [
                    v
                    for m in months
                    if m in history and (v := ns[c.criterion][m][chw].n) is not None
                ]
                n = forecast(series, predictor).value
                breakdown = {**(observed.breakdown or {}), "observed_n": observed.n}
            components.append(
                ComponentScore(c.criterion, c.indicator_id, c.slot, c.weight, n, breakdown)
            )
        composite = compose(components, excluded)
        flags = []
        if predicting and len(history) < MIN_HISTORY:
            flags.append(SHORT_HISTORY)
        if not composite.contributions:
            flags.append(NO_DATA)
        elif composite.absent_criteria:
            flags.append(PARTIAL_DATA)
        scored.append(
            _Scored(
                current,
                composite.score,
                tuple(flags),
                composite.contributions,
                composite.absent_criteria,
            )
        )
    return _rank(scored)


def _rank(scored: list[_Scored]) -> tuple[RankedChw, ...]:
    units: dict[str, list[_Scored]] = defaultdict(list)
    for s in scored:
        units[s.row.placement.supervisor_area_uuid].append(s)
    ranked: list[RankedChw] = []
    for unit in sorted(
        units, key=lambda u: (units[u][0].row.placement.supervisor_area_name or "", u)
    ):
        ordered = sorted(units[unit], key=lambda s: (-s.score, s.row.chw_id))
        ranked.extend(
            RankedChw(
                chw_id=s.row.chw_id,
                chw_name=s.row.chw_name,
                ranking_unit_id=unit,
                ranking_unit_name=s.row.placement.supervisor_area_name,
                rank=position,
                priority_score=s.score,
                flags=s.flags,
                contributions=s.contributions,
                absent_criteria=s.absent_criteria,
                placement=s.row.placement,
            )
            for position, s in enumerate(ordered, start=1)
        )
    return tuple(ranked)
