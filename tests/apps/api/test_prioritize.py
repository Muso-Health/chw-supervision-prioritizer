import json

import pytest
from pydantic import SecretStr

from config.settings import Settings
from tests.apps.api.support import (
    CREDENTIAL,
    MONTH,
    SITE,
    SYNTHETIC,
    client,
    client_without_confirmed_config,
)

pytestmark = pytest.mark.integration

REQUEST = {"pool_id": SITE, "month": MONTH}


def guarded() -> Settings:
    return Settings(trial_credential=SecretStr(CREDENTIAL))


async def test_json_request_returns_the_ranking() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", json=REQUEST)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    assert body["query"]["month"] == MONTH
    assert body["query"]["pool"] == {"level": "c10_site_uuid", "id": SITE}
    assert body["query"]["model"] == "naive"
    assert body["query"]["excluded_criteria"] == []
    assert body["query"]["generated_at"] == "2026-12-08T09:00:00Z"
    site_chws = {r.chw_id for r in SYNTHETIC if r.placement.site_uuid == SITE}
    assert {item["chw_id"] for item in body["ranking"]} <= site_chws
    assert body["ranking"][0]["rank"] == 1


async def test_multipart_trial_request_carries_the_json_in_a_text_part() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", files={"text": (None, json.dumps(REQUEST))})

    assert response.status_code == 200
    assert response.json()["query"]["pool"]["id"] == SITE


async def test_a_trial_without_files_arrives_form_encoded() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", data={"text": json.dumps(REQUEST)})

    assert response.status_code == 200
    assert response.json()["query"]["pool"]["id"] == SITE


async def test_multipart_without_text_part_is_rejected() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", data={"other": "x"})

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_FAILED"


async def test_text_that_is_not_json_is_rejected() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", data={"text": "rank my CHWs please"})

    assert response.status_code == 422
    assert "JSON" in response.json()["message"]


async def test_another_media_type_is_unsupported() -> None:
    async with client() as http:
        response = await http.post(
            "/v1/prioritize", content="x", headers={"content-type": "text/plain"}
        )

    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_MEDIA_TYPE"


async def test_the_configured_credential_is_required() -> None:
    async with client(guarded()) as http:
        missing = await http.post("/v1/prioritize", json=REQUEST)
        wrong = await http.post("/v1/prioritize", json=REQUEST, headers={"X-Api-Key": "nope"})
        right = await http.post("/v1/prioritize", json=REQUEST, headers={"X-Api-Key": CREDENTIAL})

    assert missing.status_code == 401
    assert missing.json()["code"] == "NOT_AUTHENTICATED"
    assert wrong.status_code == 401
    assert CREDENTIAL not in wrong.text
    assert right.status_code == 200


async def test_the_credential_header_name_is_configurable() -> None:
    settings = Settings(
        trial_credential=SecretStr(CREDENTIAL), trial_credential_header="X-Trial-Key"
    )
    async with client(settings) as http:
        response = await http.post(
            "/v1/prioritize",
            data={"text": json.dumps(REQUEST)},
            headers={"X-Trial-Key": CREDENTIAL},
        )

    assert response.status_code == 200


async def test_the_request_id_is_echoed() -> None:
    async with client() as http:
        response = await http.post(
            "/v1/prioritize", json=REQUEST, headers={"X-Request-Id": "req-42"}
        )
        failed = await http.post("/v1/prioritize", json={}, headers={"X-Request-Id": "req-43"})

    assert response.headers["X-Request-Id"] == "req-42"
    assert failed.headers["X-Request-Id"] == "req-43"


async def test_a_trailing_slash_is_never_redirected() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize/", json=REQUEST)

    assert response.status_code == 404


async def test_unknown_pool_is_not_found() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", json=REQUEST | {"pool_id": "nowhere"})

    assert response.status_code == 404
    assert response.json()["code"] == "POOL_NOT_FOUND"


@pytest.mark.parametrize(
    "body",
    [
        {"month": MONTH},
        {"pool_id": SITE, "month": "November"},
        {"pool_id": SITE, "month": MONTH, "model": "arima"},
        {"pool_id": SITE, "month": MONTH, "excluded_criteria": ["unknown"]},
        {"pool_id": SITE, "month": MONTH, "surprise": 1},
    ],
)
async def test_invalid_requests_are_rejected(body: dict[str, object]) -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_FAILED"


async def test_excluded_criteria_and_model_override_are_applied() -> None:
    body = REQUEST | {"excluded_criteria": ["stock_outs"], "model": "ewma"}
    async with client() as http:
        response = await http.post("/v1/prioritize", json=body)

    payload = response.json()
    assert payload["query"]["excluded_criteria"] == ["stock_outs"]
    assert payload["query"]["model"] == "ewma"
    for item in payload["ranking"]:
        assert "stock_outs" not in {c["criterion"] for c in item["contributions"]}
        assert "stock_outs" not in item["absent_criteria"]


async def test_the_chw_filter_limits_the_ranking() -> None:
    chw = next(r.chw_id for r in SYNTHETIC if r.placement.site_uuid == SITE)
    async with client() as http:
        response = await http.post("/v1/prioritize", json=REQUEST | {"chw_ids": [chw]})

    assert [item["chw_id"] for item in response.json()["ranking"]] == [chw]


async def test_an_unavailable_config_is_503() -> None:
    from pathlib import Path

    async with client(Settings(config_path=Path("missing.json"))) as http:
        response = await http.post("/v1/prioritize", json=REQUEST)

    assert response.status_code == 503
    assert response.json()["code"] == "CONFIG_UNAVAILABLE"


async def test_no_confirmed_catalog_config_is_a_typed_503() -> None:
    async with client_without_confirmed_config() as http:
        response = await http.post("/v1/prioritize", json=REQUEST)

    assert response.status_code == 503
    assert response.json() == {
        "code": "CONFIG_NOT_FOUND",
        "message": "AI system 'prioritizer' has no confirmed configuration",
    }


async def test_an_oversized_request_body_is_rejected() -> None:
    body = REQUEST | {"chw_ids": ["x" * 100] * 5000}
    async with client() as http:
        response = await http.post("/v1/prioritize", json=body)

    assert response.status_code == 413
    assert response.json()["code"] == "PAYLOAD_TOO_LARGE"
