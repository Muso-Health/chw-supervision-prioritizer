from pydantic import SecretStr

from config.settings import Settings
from tests.apps.api.support import client

PATH = "/.well-known/ai-system-manifest.json"


async def test_the_manifest_is_public_and_declares_the_trial_and_the_configuration() -> None:
    settings = Settings(
        public_base_url="https://prioritizer.example.org",
        trial_credential=SecretStr("super-secret-value"),
    )
    async with client(settings) as http:
        response = await http.get(PATH)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert len(response.content) <= 64 * 1024
    manifest = response.json()
    assert manifest["manifest_version"] == 1
    assert manifest["capabilities"]["trial"] == {
        "endpoint": "https://prioritizer.example.org/v1/prioritize",
        "input": "free_text",
        "output": "json",
        "credential_header": "X-Api-Key",
    }
    assert manifest["capabilities"]["configuration"] == {
        "schema": "urn:data-catalog:ai-system-configuration:1"
    }
    assert set(manifest["capabilities"]) == {"trial", "configuration"}
    assert "super-secret-value" not in response.text


async def test_without_a_public_base_url_the_endpoint_uses_the_request_host() -> None:
    async with client() as http:
        response = await http.get(PATH, headers={"host": "svc.run.app"})

    trial = response.json()["capabilities"]["trial"]
    assert trial["endpoint"] == "https://svc.run.app/v1/prioritize"


async def test_the_manifest_declares_neither_a_prompt_nor_own_instructions() -> None:
    async with client() as http:
        response = await http.get(PATH)

    capabilities = response.json()["capabilities"]
    assert "prompt" not in capabilities
    assert "own_instructions" not in capabilities
