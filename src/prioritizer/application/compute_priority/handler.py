from prioritizer.application.active_config import load_config
from prioritizer.application.compute_priority.command import PrioritizeCommand
from prioritizer.application.compute_priority.response import (
    ContributionView,
    HierarchyView,
    PrioritizeResponse,
    RankedChwView,
    SkippedChwView,
)
from prioritizer.application.errors import InvalidRequest, PoolNotFound
from prioritizer.application.ports.clock import Clock
from prioritizer.application.ports.config_provider import ConfigProvider
from prioritizer.application.ports.inputs_reader import InputsReader
from prioritizer.domain.config import PredictorModel, PredictorSpec, PrioritizerConfig
from prioritizer.domain.inputs import Month
from prioritizer.domain.ranking import RankedChw, rank_pool


class ComputePriority:
    def __init__(
        self,
        inputs_reader: InputsReader,
        config_provider: ConfigProvider,
        clock: Clock,
        *,
        history_months: int,
    ) -> None:
        self._inputs = inputs_reader
        self._config = config_provider
        self._clock = clock
        self._history_months = history_months

    async def __call__(self, command: PrioritizeCommand) -> PrioritizeResponse:
        if not command.pool_id.strip():
            raise InvalidRequest("pool_id: required")
        try:
            month = Month.parse(command.month)
        except ValueError as exc:
            raise InvalidRequest(f"month: {exc}") from exc
        config = await load_config(self._config)
        predictor = _predictor(config, command.model)
        excluded = _excluded(config, command.excluded_criteria)
        rows = await self._inputs.read(
            config.peer_pool_level, command.pool_id, month.window(self._history_months)
        )
        result = rank_pool(
            config,
            rows,
            month,
            predictor,
            pool_id=command.pool_id,
            excluded=frozenset(excluded),
            chw_ids=None if command.chw_ids is None else frozenset(command.chw_ids),
        )
        if not result.found:
            raise PoolNotFound(
                f"no inputs for {config.peer_pool_level}={command.pool_id} in {month}"
            )
        return PrioritizeResponse(
            month=str(month),
            pool_level=config.peer_pool_level,
            pool_id=command.pool_id,
            model=predictor.model.value,
            excluded_criteria=excluded,
            config_version=config.config_version,
            generated_at=self._clock.now(),
            ranking=tuple(_view(r) for r in result.ranking),
            skipped=tuple(SkippedChwView(s.chw_id, s.reason) for s in result.skipped),
        )


def _predictor(config: PrioritizerConfig, model: str | None) -> PredictorSpec:
    if model is None or model == config.predictor.model.value:
        return config.predictor
    try:
        return PredictorSpec(PredictorModel(model))
    except ValueError as exc:
        names = ", ".join(m.value for m in PredictorModel)
        raise InvalidRequest(f"model: one of {names}") from exc


def _excluded(config: PrioritizerConfig, requested: tuple[str, ...]) -> tuple[str, ...]:
    unknown = sorted(set(requested) - set(config.criteria))
    if unknown:
        raise InvalidRequest(f"excluded_criteria: unknown {', '.join(unknown)}")
    excluded = tuple(c for c in config.criteria if c in requested)
    if len(excluded) == len(config.criteria):
        raise InvalidRequest("excluded_criteria: at least one criterion must stay active")
    return excluded


def _view(r: RankedChw) -> RankedChwView:
    return RankedChwView(
        chw_id=r.chw_id,
        chw_name=r.chw_name,
        ranking_unit_id=r.ranking_unit_id,
        ranking_unit_name=r.ranking_unit_name,
        rank=r.rank,
        priority_score=r.priority_score,
        flags=r.flags,
        contributions=tuple(
            ContributionView(
                criterion=c.criterion,
                indicator_id=c.indicator_id,
                slot=c.slot,
                n=c.n,
                weight=c.weight,
                contribution=c.contribution,
                breakdown=c.breakdown,
            )
            for c in r.contributions
        ),
        absent_criteria=r.absent_criteria,
        hierarchy=HierarchyView(
            country=r.placement.country,
            c10_site_uuid=r.placement.site_uuid,
            c10_site_name=r.placement.site_name,
            c20_health_area_uuid=r.placement.health_area_uuid,
            c20_health_area_name=r.placement.health_area_name,
            c30_supervisor_area_uuid=r.ranking_unit_id,
            c30_supervisor_area_name=r.placement.supervisor_area_name,
            c30_supervisor_uuid=r.placement.supervisor_uuid,
            c30_supervisor_name=r.placement.supervisor_name,
            cscom_area=r.placement.cscom_area,
            c40_chw_area_uuid=r.placement.chw_area_uuid,
            c40_chw_area_name=r.placement.chw_area_name,
        ),
    )
