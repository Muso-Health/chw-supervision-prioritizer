import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Self

from prioritizer.domain.inputs import ChwMonth, Month
from prioritizer.infrastructure.inputs.records import rows_from_records


class FakeInputsReader:
    """In-memory inputs with the BigQuery reader's semantics: every window row of the CHWs that
    have a row in the pool. A file is mapped on each read, so a broken row fails the read."""

    def __init__(
        self,
        rows: Sequence[ChwMonth] = (),
        *,
        load: Callable[[], Sequence[ChwMonth]] | None = None,
    ) -> None:
        fixed = tuple(rows)
        self._load = load or (lambda: fixed)

    @classmethod
    def from_file(cls, path: Path) -> Self:
        records = json.loads(path.read_text(encoding="utf-8"))
        return cls(load=lambda: rows_from_records(records))

    async def read(self, pool_level: str, pool_id: str, months: Sequence[Month]) -> list[ChwMonth]:
        wanted = set(months)
        window = [r for r in self._load() if r.month in wanted]
        members = {r.chw_id for r in window if r.level(pool_level) == pool_id}
        return [r for r in window if r.chw_id in members]
