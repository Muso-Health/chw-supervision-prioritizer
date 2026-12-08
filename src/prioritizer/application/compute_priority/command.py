from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PrioritizeCommand:
    """`pool_id` is the value of the config's peer_pool_level (default c10_site_uuid);
    `month` (YYYY-MM) is the latest month of data."""

    pool_id: str
    month: str
    model: str | None = None
    excluded_criteria: tuple[str, ...] = ()
    chw_ids: tuple[str, ...] | None = None
