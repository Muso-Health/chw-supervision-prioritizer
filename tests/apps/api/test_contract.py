import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from tests.apps.api.support import MONTH, SITE, client

CONTRACT = Path(__file__).resolve().parents[3] / "src/apps/api/contract"


def schema(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((CONTRACT / f"{name}.schema.json").read_text())
    return loaded


def validator(name: str) -> Draft202012Validator:
    s = schema(name)
    Draft202012Validator.check_schema(s)
    return Draft202012Validator(s)


def test_the_schemas_are_draft_2020_12() -> None:
    for name in ("prioritize_request", "prioritize_response"):
        assert schema(name)["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize(
    "sample",
    [
        {"pool_id": "site-1", "month": "2026-11"},
        {
            "pool_id": "site-1",
            "month": "2026-11",
            "model": "holt",
            "excluded_criteria": ["stock_outs"],
            "chw_ids": ["chw-1"],
        },
    ],
)
def test_sample_requests_validate(sample: dict[str, Any]) -> None:
    validator("prioritize_request").validate(sample)


@pytest.mark.parametrize(
    "sample",
    [
        {"month": "2026-11"},
        {"pool_id": "site-1", "month": "2026-1"},
        {"pool_id": "site-1", "month": "2026-11", "model": "arima"},
        {"pool_id": "site-1", "month": "2026-11", "extra": True},
        {"pool_id": "", "month": "2026-11"},
    ],
)
def test_invalid_requests_do_not_validate(sample: dict[str, Any]) -> None:
    assert not validator("prioritize_request").is_valid(sample)


@pytest.mark.parametrize("model", ["naive", "ewma", "holt"])
async def test_responses_validate_and_keep_their_invariants(model: str) -> None:
    async with client() as http:
        response = await http.post(
            "/v1/prioritize",
            json={
                "pool_id": SITE,
                "month": MONTH,
                "model": model,
                "excluded_criteria": ["data_quality"],
            },
        )
    body = response.json()

    validator("prioritize_response").validate(body)
    assert body["ranking"]
    assert body["skipped"] == []
    for item in body["ranking"]:
        contributions = [c["contribution"] for c in item["contributions"]]
        assert contributions == sorted(contributions, reverse=True)
        assert sum(contributions) == item["priority_score"]
        if item["contributions"]:
            assert sum(c["weight"] for c in item["contributions"]) == pytest.approx(1.0)
        for c in item["contributions"]:
            assert c["contribution"] == pytest.approx(c["weight"] * c["n"])
        criteria = {c["criterion"] for c in item["contributions"]}
        assert "data_quality" not in criteria | set(item["absent_criteria"])
        assert not criteria & set(item["absent_criteria"])
    assert len(response.content) <= 1024 * 1024


async def test_ranks_restart_within_each_supervisor_area() -> None:
    async with client() as http:
        body = (await http.post("/v1/prioritize", json={"pool_id": SITE, "month": MONTH})).json()

    by_unit: dict[str, list[int]] = {}
    for item in body["ranking"]:
        by_unit.setdefault(item["ranking_unit"]["id"], []).append(item["rank"])
    assert len(by_unit) > 1
    assert all(ranks == list(range(1, len(ranks) + 1)) for ranks in by_unit.values())


async def test_each_ranked_chw_carries_its_hierarchy_top_down() -> None:
    async with client() as http:
        body = (await http.post("/v1/prioritize", json={"pool_id": SITE, "month": MONTH})).json()

    for item in body["ranking"]:
        hierarchy = item["hierarchy"]
        assert list(hierarchy) == [
            "country",
            "c10_site_uuid",
            "c10_site_name",
            "c20_health_area_uuid",
            "c20_health_area_name",
            "c30_supervisor_area_uuid",
            "c30_supervisor_area_name",
            "c30_supervisor_uuid",
            "c30_supervisor_name",
            "cscom_area",
            "c40_chw_area_uuid",
            "c40_chw_area_name",
        ]
        assert hierarchy["country"] in ("mali", "rci")
        assert hierarchy["c10_site_uuid"] == SITE
        assert hierarchy["c30_supervisor_area_uuid"] == item["ranking_unit"]["id"]


async def test_schema_endpoint_serves_the_committed_files() -> None:
    async with client() as http:
        response = await http.get("/schema")

    assert response.status_code == 200
    assert response.json() == {
        "input": schema("prioritize_request"),
        "output": schema("prioritize_response"),
    }


@pytest.mark.parametrize(
    "sample",
    [
        {"pool_id": "site-1", "month": "2026-11"},
        {"pool_id": "site-1", "month": "2026-11", "model": None, "chw_ids": None},
        {"pool_id": "site-1", "month": "2026-00"},
        {"pool_id": "site-1", "month": "2026-11", "excluded_criteria": ["a", "a"]},
        {"pool_id": "site-1", "month": "2026-11", "excluded_criteria": [""]},
        {"pool_id": "site-1", "month": "2026-11", "chw_ids": [""]},
        {"pool_id": "x" * 201, "month": "2026-11"},
        {"pool_id": 7, "month": "2026-11"},
    ],
)
def test_the_request_model_agrees_with_the_committed_schema(sample: dict[str, Any]) -> None:
    from pydantic import ValidationError

    from apps.api.schemas.prioritize import PrioritizeRequest

    try:
        PrioritizeRequest.model_validate(sample)
        accepted = True
    except ValidationError:
        accepted = False
    assert accepted == validator("prioritize_request").is_valid(sample)
