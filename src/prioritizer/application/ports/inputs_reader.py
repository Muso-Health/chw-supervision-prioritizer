from collections.abc import Sequence
from typing import Protocol

from prioritizer.domain.inputs import ChwMonth, Month


class InputsReader(Protocol):
    async def read(self, pool_level: str, pool_id: str, months: Sequence[Month]) -> list[ChwMonth]:
        """Rows of the pool (CHWs whose `pool_level` equals `pool_id`) for those months.
        Raises InputsUnavailable when the source fails."""
        ...
