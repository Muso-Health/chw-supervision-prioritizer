"""Deterministic synthetic rows of the inputs fact table, so the pipeline runs without
BigQuery. Each CHW carries a latent need in [0, 1] that drifts month to month; every slot is
drawn around it, so the components agree more often than not."""

import random
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month
from prioritizer.infrastructure.inputs.records import record_from_row

COUNTRIES = ("mali", "rci")
FAKE_MONTHS = 12
DEFINITION_CREATED_AT = datetime(2025, 1, 1, tzinfo=UTC)

_NAMESPACE = uuid.UUID("6f1c2a1e-3b7d-4e55-9b0a-0c8d1e2f3a4b")


def _uuid(*parts: object) -> str:
    return str(uuid.uuid5(_NAMESPACE, "/".join(map(str, parts))))


def _clip(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return min(high, max(low, value))


def _values(rng: random.Random, need: float, months_since_exam: int) -> dict[str, float | None]:
    def rate(spread: float = 0.12) -> float:
        return round(_clip(1 - need + rng.gauss(0, spread) - 0.1), 3)

    has_exam = rng.random() > 0.1
    exam = round(_clip(19 - 12 * need + rng.gauss(0, 2), 0, 20), 1) if has_exam else None
    objective = round(_clip(18 - 12 * need + rng.gauss(0, 2), 0, 20), 1)
    confidence = 0.0 if rng.random() < 0.15 else round(rng.uniform(1, 8), 2)
    negative = round(confidence * _clip(need + rng.gauss(0, 0.15)), 2)
    return {
        "i1": rate(),
        "i2": rate(),
        "i3": float(max(0, round(30 * (1 - need) + rng.gauss(0, 4)))),
        "i4": rate(0.15),
        "i5": exam,
        "i6": float(months_since_exam) if has_exam else None,
        "i7": None if rng.random() < 0.12 else objective,
        "i8": negative,
        "i9": confidence,
        "i10": rate(0.18),
        "i11": float(max(0, round(12 * need + rng.gauss(0, 3)))),
        "i12": round(_clip(0.25 * need + rng.gauss(0, 0.04), 0, 1), 3),
        "i13": float(max(0, round(10 * need + rng.gauss(0, 2)))),
        "i14": float(rng.randint(0, 3)),
        "i15": round(_clip(rng.uniform(0.05, 0.45)), 3),
        "i16": float(rng.randint(40, 160)),
    }


def generate_rows(
    *,
    seed: int = 7,
    end: Month,
    months: int = 6,
    sites: int = 3,
    health_areas_per_site: int = 2,
    supervisor_areas_per_health_area: int = 2,
    chws_per_supervisor_area: int = 5,
    countries: Sequence[str] = COUNTRIES,
) -> list[ChwMonth]:
    """Site s belongs to countries[(s - 1) % len(countries)]: by default mali, rci, mali..."""
    rng = random.Random(seed)
    window = end.window(months)
    rows: list[ChwMonth] = []
    chw_number = 0
    for s in range(1, sites + 1):
        for h in range(1, health_areas_per_site + 1):
            for a in range(1, supervisor_areas_per_health_area + 1):
                for _ in range(chws_per_supervisor_area):
                    chw_number += 1
                    placement = ChwPlacement(
                        chw_area_uuid=_uuid(seed, "chw-area", chw_number),
                        chw_area_name=f"CHW area {chw_number:03d}",
                        cscom_area=f"CSCOM {s}-{h}",
                        supervisor_area_uuid=_uuid(seed, "supervisor-area", s, h, a),
                        supervisor_area_name=f"Supervision area {s}-{h}-{a}",
                        supervisor_uuid=_uuid(seed, "supervisor", s, h, a),
                        supervisor_name=f"Supervisor {s}-{h}-{a}",
                        health_area_uuid=_uuid(seed, "health-area", s, h),
                        health_area_name=f"Health area {s}-{h}",
                        site_uuid=_uuid(seed, "site", s),
                        site_name=f"Site {s}",
                        country=countries[(s - 1) % len(countries)],
                    )
                    chw_id = _uuid(seed, "chw", chw_number)
                    joined = rng.choice(window[-2:]) if rng.random() < 0.15 else window[0]
                    need = rng.random()
                    months_since_exam = rng.randint(0, 18)
                    for month in window:
                        need = _clip(need + rng.gauss(0, 0.08))
                        if month < joined:
                            continue
                        rows.append(
                            ChwMonth(
                                month=month,
                                chw_id=chw_id,
                                chw_name=f"CHW {chw_number:03d}",
                                placement=placement,
                                values=_values(rng, need, months_since_exam),
                            )
                        )
                        months_since_exam += 1
    return rows


def computed_at(month: Month) -> datetime:
    """When the synthetic pipeline computed `month`: 02:00 UTC on the first of the next month."""
    following = month.minus(-1)
    return datetime(following.year, following.month, 1, 2, tzinfo=UTC)


def synthetic_records(rows: Sequence[ChwMonth]) -> list[dict[str, Any]]:
    """The rows as records of the fact table, with deterministic timestamps."""
    return [
        record_from_row(
            r, definition_created_at=DEFINITION_CREATED_AT, computed_at=computed_at(r.month)
        )
        for r in rows
    ]
