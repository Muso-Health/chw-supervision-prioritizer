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
MISSING_PEER_POOL_KEY = "missing_peer_pool_key"
MISSING_RANKING_UNIT = "missing_ranking_unit"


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
class SkippedChw:
    chw_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class PoolRanking:
    ranking: tuple[RankedChw, ...]
    skipped: tuple[SkippedChw, ...]
    found: bool
    """Whether the pool has any CHW in the month, before the `chw_ids` filter."""


@dataclass(frozen=True, slots=True)
class _Scored:
    row: ChwMonth
    unit: str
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
    pool_id: str | None = None,
    excluded: frozenset[str] = frozenset(),
    chw_ids: frozenset[str] | None = None,
) -> PoolRanking:
    """Predicted priority of every CHW of the pool active in `month`, ranked within its
    supervisor area. `rows` are the pool CHWs' rows (the reader decides membership). A row
    counts for the pool when its `peer_pool_level` key equals `pool_id` (any non-null key when
    `pool_id` is None); a row with another key is ignored. A CHW whose row of the month lacks
    the pool key or its supervisor area is skipped with a reason. Components are normalized
    per month among the pool's rows; each component's history is forecast with the predictor,
    then composed, so contributions stay additive. Fewer than 3 months of history: naive."""
    level = config.peer_pool_level

    def in_pool(r: ChwMonth) -> bool:
        key = r.level(level)
        return key is not None and (pool_id is None or key == pool_id)

    histories: dict[str, dict[Month, ChwMonth]] = defaultdict(dict)
    for r in rows:
        if r.month <= month and in_pool(r):
            histories[r.chw_id][r.month] = r
    current = {
        r.chw_id: r for r in rows if r.month == month and (in_pool(r) or r.level(level) is None)
    }
    wanted = {c: r for c, r in current.items() if chw_ids is None or c in chw_ids}
    skipped: list[SkippedChw] = []
    placeable: dict[str, str] = {}
    for chw, r in sorted(wanted.items()):
        unit = r.placement.supervisor_area_uuid
        if r.level(level) is None:
            skipped.append(SkippedChw(chw, MISSING_PEER_POOL_KEY))
        elif unit is None:
            skipped.append(SkippedChw(chw, MISSING_RANKING_UNIT))
        else:
            placeable[chw] = unit

    months = sorted({m for h in histories.values() for m in h})
    active = [c for c in config.components if c.criterion not in excluded]
    ns: dict[str, dict[Month, dict[str, ComponentValue]]] = {
        c.criterion: {m: component_ns(c, histories, m) for m in months} for c in active
    }
    predictor = build_predictor(predictor_spec)
    predicting = predictor_spec.model is not PredictorModel.NAIVE
    scored: list[_Scored] = []
    for chw, unit in placeable.items():
        history = histories[chw]
        row = history[month]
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
        if (composite.contributions and composite.absent_criteria) or not row.hierarchy_complete:
            flags.append(PARTIAL_DATA)
        scored.append(
            _Scored(
                row,
                unit,
                composite.score,
                tuple(flags),
                composite.contributions,
                composite.absent_criteria,
            )
        )
    return PoolRanking(_rank(scored), tuple(skipped), found=bool(current))


def _rank(scored: list[_Scored]) -> tuple[RankedChw, ...]:
    units: dict[str, list[_Scored]] = defaultdict(list)
    for s in scored:
        units[s.unit].append(s)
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
