import json
from collections.abc import Sequence
from pathlib import Path
from typing import Self

from prioritizer.domain.inputs import ChwMonth, Month
from prioritizer.infrastructure.inputs.records import row_from_record


class FakeInputsReader:
    def __init__(self, rows: Sequence[ChwMonth]) -> None:
        self._rows = tuple(rows)

    @classmethod
    def from_file(cls, path: Path) -> Self:
        return cls([row_from_record(r) for r in json.loads(path.read_text(encoding="utf-8"))])

    async def read(self, pool_level: str, pool_id: str, months: Sequence[Month]) -> list[ChwMonth]:
        wanted = set(months)
        return [r for r in self._rows if r.month in wanted and r.level(pool_level) == pool_id]
