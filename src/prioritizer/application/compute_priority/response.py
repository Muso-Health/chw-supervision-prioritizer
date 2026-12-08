from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ContributionView:
    criterion: str
    indicator_id: str
    slot: str
    n: float
    weight: float
    contribution: float
    breakdown: Mapping[str, float] | None


@dataclass(frozen=True, slots=True)
class HierarchyView:
    """Where the CHW sits, top down, named after the columns of the inputs table."""

    country: str
    c10_site_uuid: str | None
    c10_site_name: str | None
    c20_health_area_uuid: str | None
    c20_health_area_name: str | None
    c30_supervisor_area_uuid: str
    c30_supervisor_area_name: str | None
    c30_supervisor_uuid: str | None
    c30_supervisor_name: str | None
    cscom_area: str | None
    c40_chw_area_uuid: str | None
    c40_chw_area_name: str | None


@dataclass(frozen=True, slots=True)
class RankedChwView:
    chw_id: str
    chw_name: str | None
    ranking_unit_id: str
    ranking_unit_name: str | None
    rank: int
    priority_score: float
    flags: tuple[str, ...]
    contributions: tuple[ContributionView, ...]
    absent_criteria: tuple[str, ...]
    hierarchy: HierarchyView


@dataclass(frozen=True, slots=True)
class SkippedChwView:
    chw_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class PrioritizeResponse:
    month: str
    pool_level: str
    pool_id: str
    model: str
    excluded_criteria: tuple[str, ...]
    config_version: str
    generated_at: datetime
    ranking: tuple[RankedChwView, ...]
    skipped: tuple[SkippedChwView, ...]
