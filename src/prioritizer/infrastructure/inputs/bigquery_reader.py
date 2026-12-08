import asyncio
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from prioritizer.application.errors import InputsUnavailable
from prioritizer.domain.config import POOL_LEVELS
from prioritizer.domain.inputs import ChwMonth, Month
from prioritizer.infrastructure.inputs.records import COLUMNS, rows_from_records

QueryRunner = Callable[[str, Mapping[str, Any]], Iterable[Mapping[str, Any]]]

_clients: dict[str, Any] = {}


class BigQueryInputsReader:
    """Reads the inputs fact table (grain month x c40_chw): every row in the window of the CHWs
    that have a row in the pool, so a month without the pool key still reaches the ranking (to
    be skipped). A recomputed month keeps its latest computed_at row; a row with a null NOT
    NULL column makes the read unavailable."""

    def __init__(self, run_query: QueryRunner, *, table: str) -> None:
        self._run_query = run_query
        self._table = table

    @property
    def table(self) -> str:
        return self._table

    def _sql(self, pool_level: str) -> str:
        if pool_level not in POOL_LEVELS:
            raise ValueError(f"unknown pool level {pool_level!r}")
        return (
            f"SELECT {', '.join(COLUMNS)}\n"
            f"FROM `{self._table}`\n"
            "WHERE month BETWEEN @start AND @end\n"
            "AND c40_chw_id IN (\n"
            f"  SELECT c40_chw_id FROM `{self._table}`\n"
            f"  WHERE {pool_level} = @pool_id AND month BETWEEN @start AND @end\n"
            ")\n"
            "QUALIFY ROW_NUMBER() OVER "
            "(PARTITION BY month, c40_chw_id ORDER BY computed_at DESC) = 1"
        )

    async def read(self, pool_level: str, pool_id: str, months: Sequence[Month]) -> list[ChwMonth]:
        sql = self._sql(pool_level)
        params = {
            "pool_id": pool_id,
            "start": f"{min(months)}-01",
            "end": f"{max(months)}-01",
        }
        try:
            records = await asyncio.to_thread(lambda: list(self._run_query(sql, params)))
        except Exception as exc:
            raise InputsUnavailable(f"BigQuery read failed: {type(exc).__name__}") from exc
        return rows_from_records(records)


def bigquery_query_runner(project: str) -> QueryRunner:
    """The real runner; needs the `bigquery` extra. Dates are bound as DATE parameters. The
    client is created on the first query, so wiring needs neither the library nor credentials."""

    def run(sql: str, params: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        from google.cloud import bigquery

        client = _clients.get(project)
        if client is None:
            client = _clients[project] = bigquery.Client(project=project)
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("pool_id", "STRING", params["pool_id"]),
                bigquery.ScalarQueryParameter("start", "DATE", params["start"]),
                bigquery.ScalarQueryParameter("end", "DATE", params["end"]),
            ]
        )
        return [dict(row.items()) for row in client.query(sql, job_config=job_config).result()]

    return run
