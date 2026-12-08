"""The missing-data policy end to end, over a file-backed fake inputs table."""

import json
from pathlib import Path
from typing import Any

import pytest

from config.settings import Settings
from prioritizer.infrastructure.inputs.synthetic import synthetic_records
from tests.apps.api.support import MONTH, SITE, SYNTHETIC, client
from tests.apps.api.test_contract import validator

CURRENT = f"{MONTH}-01"
RECORDS = synthetic_records(SYNTHETIC)
POOL = [r for r in RECORDS if r["c10_site_uuid"] == SITE and r["month"] == CURRENT]
NO_UNIT, NO_POOL_KEY, NO_NAME = (r["c40_chw_id"] for r in POOL[:3])


def edited(**by_chw: dict[str, Any]) -> list[dict[str, Any]]:
    records = [dict(r) for r in RECORDS]
    for r in records:
        if r["month"] == CURRENT and r["c40_chw_id"] in by_chw:
            r.update(by_chw[r["c40_chw_id"]])
    return records


async def prioritize(tmp_path: Path, records: list[dict[str, Any]]) -> Any:
    path = tmp_path / "inputs.json"
    path.write_text(json.dumps(records))
    async with client(Settings(fake_inputs_path=path)) as http:
        return await http.post("/v1/prioritize", json={"pool_id": SITE, "month": MONTH})


MIX = {
    NO_UNIT: {"c30_supervisor_area_uuid": None},
    NO_POOL_KEY: {"c10_site_uuid": None},
    NO_NAME: {"c40_chw_name": None, "cscom_area": None},
}


@pytest.mark.parametrize(
    "column", ["month", "country", "c40_chw_id", "definition_created_at", "computed_at"]
)
async def test_a_row_missing_a_not_null_column_fails_naming_it(tmp_path: Path, column: str) -> None:
    response = await prioritize(tmp_path, edited(**{NO_NAME: {column: None}}))

    assert response.status_code == 503
    assert response.json()["code"] == "INPUTS_UNAVAILABLE"
    assert column in response.json()["message"]


async def test_a_chw_without_a_ranking_unit_is_skipped_the_rest_ranked(tmp_path: Path) -> None:
    body = (await prioritize(tmp_path, edited(**{NO_UNIT: MIX[NO_UNIT]}))).json()

    ranked = {item["chw_id"] for item in body["ranking"]}
    assert NO_UNIT not in ranked
    assert len(ranked) == len(POOL) - 1
    assert body["skipped"] == [{"chw_id": NO_UNIT, "reason": "missing_ranking_unit"}]


async def test_a_chw_without_the_pool_key_is_skipped(tmp_path: Path) -> None:
    body = (await prioritize(tmp_path, edited(**{NO_POOL_KEY: MIX[NO_POOL_KEY]}))).json()

    assert NO_POOL_KEY not in {item["chw_id"] for item in body["ranking"]}
    assert body["skipped"] == [{"chw_id": NO_POOL_KEY, "reason": "missing_peer_pool_key"}]


async def test_a_chw_missing_only_names_is_ranked_partial_with_nulls(tmp_path: Path) -> None:
    body = (await prioritize(tmp_path, edited(**{NO_NAME: MIX[NO_NAME]}))).json()

    [item] = [i for i in body["ranking"] if i["chw_id"] == NO_NAME]
    assert item["chw_name"] is None
    assert item["hierarchy"]["cscom_area"] is None
    assert "partial_data" in item["flags"]
    assert body["skipped"] == []


async def test_a_mix_succeeds_with_ranking_and_skipped(tmp_path: Path) -> None:
    response = await prioritize(tmp_path, edited(**MIX))
    body = response.json()

    assert response.status_code == 200
    validator("prioritize_response").validate(body)
    assert {(s["chw_id"], s["reason"]) for s in body["skipped"]} == {
        (NO_UNIT, "missing_ranking_unit"),
        (NO_POOL_KEY, "missing_peer_pool_key"),
    }
    ranked = {item["chw_id"] for item in body["ranking"]}
    assert NO_NAME in ranked
    assert not ranked & {NO_UNIT, NO_POOL_KEY}
    assert "None" not in response.text


async def test_a_mix_with_a_missing_not_null_column_fails_only_for_that(tmp_path: Path) -> None:
    other = POOL[3]["c40_chw_id"]
    response = await prioritize(tmp_path, edited(**MIX, **{other: {"country": None}}))

    assert response.status_code == 503
    assert response.json()["code"] == "INPUTS_UNAVAILABLE"
    assert "country" in response.json()["message"]
