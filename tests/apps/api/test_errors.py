from tests.apps.api.support import client


async def test_not_found_and_method_not_allowed_carry_the_error_body() -> None:
    async with client() as http:
        missing = await http.get("/nope")
        wrong_method = await http.get("/v1/prioritize")

    assert missing.status_code == 404
    assert set(missing.json()) >= {"code", "message"}
    assert wrong_method.status_code == 405
    assert wrong_method.json()["code"] == "METHOD_NOT_ALLOWED"


async def test_validation_errors_carry_details() -> None:
    async with client() as http:
        response = await http.post("/v1/prioritize", json={"month": "2026-11"})

    body = response.json()
    assert body["code"] == "VALIDATION_FAILED"
    assert body["details"]["errors"]
