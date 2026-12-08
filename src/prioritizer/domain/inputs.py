import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from functools import total_ordering

_MONTH = re.compile(r"(\d{4})-(\d{2})")


@total_ordering
@dataclass(frozen=True, slots=True)
class Month:
    year: int
    month: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise ValueError(f"month out of range: {self.month}")

    @classmethod
    def parse(cls, text: str) -> "Month":
        match = _MONTH.fullmatch(text)
        if match is None:
            raise ValueError(f"expected YYYY-MM, got {text!r}")
        return cls(int(match[1]), int(match[2]))

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Month):
            return NotImplemented
        return (self.year, self.month) < (other.year, other.month)

    @property
    def index(self) -> int:
        return self.year * 12 + self.month - 1

    def minus(self, months: int) -> "Month":
        index = self.index - months
        return Month(index // 12, index % 12 + 1)

    def window(self, months: int) -> tuple["Month", ...]:
        """The `months` months ending at this one, oldest first."""
        return tuple(self.minus(n) for n in reversed(range(months)))


@dataclass(frozen=True, slots=True)
class ChwPlacement:
    chw_area_uuid: str | None
    chw_area_name: str | None
    cscom_area: str | None
    supervisor_area_uuid: str | None
    supervisor_area_name: str | None
    supervisor_uuid: str | None
    supervisor_name: str | None
    health_area_uuid: str | None
    health_area_name: str | None
    site_uuid: str | None
    site_name: str | None
    country: str


_LEVELS = {
    "c10_site_uuid": "site_uuid",
    "c20_health_area_uuid": "health_area_uuid",
    "c30_supervisor_area_uuid": "supervisor_area_uuid",
}


@dataclass(frozen=True, slots=True)
class ChwMonth:
    """One row of the inputs fact table: a CHW in a month with its slot values i1..i16."""

    month: Month
    chw_id: str
    chw_name: str | None
    placement: ChwPlacement
    values: Mapping[str, float | None] = field(default_factory=dict)

    def level(self, pool_level: str) -> str | None:
        value: str | None = getattr(self.placement, _LEVELS[pool_level])
        return value

    @property
    def hierarchy_complete(self) -> bool:
        """Every name and id is present (country is NOT NULL)."""
        p = self.placement
        return self.chw_name is not None and all(getattr(p, f.name) is not None for f in fields(p))

    def value(self, slot: str) -> float | None:
        return self.values.get(slot)
