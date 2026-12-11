import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import SecretStr

from config.settings import Settings
from tests.apps.api.support import client

PATH = "/.well-known/ai-system-manifest.json"
EXAMPLE_CONFIG = Path(__file__).resolve().parents[3] / "config.example.json"
SLOTS = [f"i{n}" for n in range(1, 17)]
CATALOG_SUBSET = {
    "type", "properties", "required", "additionalProperties", "enum", "const", "minimum",
    "maximum", "minLength", "maxLength", "pattern", "items", "minItems", "maxItems",
    "uniqueItems", "title", "description", "$id", "$schema", "x-catalog-reference",
}  # fmt: skip
TEXT = {"type": "string", "minLength": 1, "maxLength": 200, "pattern": "\\S"}
CONFIGURATION_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "urn:data-catalog:ai-system-configuration:chw-supervision-prioritizer:1",
    "type": "object",
    "additionalProperties": False,
    "required": ["config_version", "peer_pool_level", "predictor", "components"],
    "properties": {
        "config_version": {"type": "integer", "minimum": 1},
        "peer_pool_level": {
            "enum": [
                "c10_site_uuid",
                "c20_health_area_uuid",
                "c30_supervisor_area_uuid",
            ]
        },
        "predictor": {
            "type": "object",
            "additionalProperties": False,
            "required": ["model"],
            "properties": {
                "model": {"enum": ["naive", "ewma", "holt"]},
                "params": {"type": "object"},
            },
        },
        "components": {
            "type": "array",
            "minItems": 1,
            "maxItems": 16,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["slot", "indicator_id", "criterion", "weight", "normalization"],
                "properties": {
                    "slot": {"enum": SLOTS},
                    "indicator_id": TEXT | {"x-catalog-reference": "indicator"},
                    "criterion": TEXT,
                    "weight": {"type": "number", "minimum": 0, "maximum": 1},
                    "normalization": {"enum": ["percentile", "direct"]},
                    "params": {"type": "object"},
                },
            },
        },
    },
}


def keywords(schema: Any) -> set[str]:
    if not isinstance(schema, dict):
        return set()
    found = set(schema)
    for name in ("properties",):
        for child in schema.get(name, {}).values():
            found |= keywords(child)
    for name in ("items", "additionalProperties"):
        found |= keywords(schema.get(name))
    return found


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
    assert manifest["capabilities"]["configuration"] == CONFIGURATION_SCHEMA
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


async def test_the_configuration_schema_uses_only_the_catalog_subset() -> None:
    async with client() as http:
        schema = (await http.get(PATH)).json()["capabilities"]["configuration"]

    assert keywords(schema) <= CATALOG_SUBSET
    Draft202012Validator.check_schema(schema)
    component = schema["properties"]["components"]["items"]["properties"]
    assert component["indicator_id"]["x-catalog-reference"] == "indicator"


async def test_the_example_config_is_a_valid_catalog_configuration() -> None:
    async with client() as http:
        schema = (await http.get(PATH)).json()["capabilities"]["configuration"]

    Draft202012Validator(schema).validate(json.loads(EXAMPLE_CONFIG.read_text()))


async def test_the_schema_offers_only_the_pool_levels_the_service_accepts() -> None:
    async with client() as http:
        schema = (await http.get(PATH)).json()["capabilities"]["configuration"]

    assert schema["properties"]["peer_pool_level"]["enum"] == [
        "c10_site_uuid",
        "c20_health_area_uuid",
        "c30_supervisor_area_uuid",
    ]
