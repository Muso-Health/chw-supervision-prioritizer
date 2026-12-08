from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictStr

NonEmpty = Annotated[StrictStr, Field(min_length=1)]


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("items must be unique")
    return values


class PrioritizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pool_id: StrictStr = Field(min_length=1, max_length=200)
    month: StrictStr = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    model: Literal["naive", "ewma", "holt"] | None = None
    excluded_criteria: Annotated[list[NonEmpty], AfterValidator(_unique)] = Field(
        default_factory=list
    )
    chw_ids: list[NonEmpty] | None = None


class PoolOut(BaseModel):
    level: str
    id: str


class QueryOut(BaseModel):
    month: str
    pool: PoolOut
    model: str
    excluded_criteria: list[str]
    generated_at: datetime
    config_version: str


class ContributionOut(BaseModel):
    criterion: str
    indicator_id: str
    slot: str
    n: float
    weight: float
    contribution: float
    breakdown: dict[str, float] | None = None


class RankingUnitOut(BaseModel):
    level: Literal["c30_supervisor_area_uuid"] = "c30_supervisor_area_uuid"
    id: str
    name: str | None


class HierarchyOut(BaseModel):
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


class RankedChwOut(BaseModel):
    chw_id: str
    chw_name: str | None
    ranking_unit: RankingUnitOut
    rank: int
    priority_score: float
    flags: list[str]
    contributions: list[ContributionOut]
    absent_criteria: list[str]
    hierarchy: HierarchyOut


class SkippedChwOut(BaseModel):
    chw_id: str
    reason: str


class PrioritizeOut(BaseModel):
    query: QueryOut
    ranking: list[RankedChwOut]
    skipped: list[SkippedChwOut]
