from typing import Any

from tests.apps.api.support import client


def _refs(node: Any) -> list[str]:
    if isinstance(node, dict):
        found = [node["$ref"]] if isinstance(node.get("$ref"), str) else []
        return found + [r for v in node.values() for r in _refs(v)]
    if isinstance(node, list):
        return [r for v in node for r in _refs(v)]
    return []


async def test_every_reference_resolves_and_both_bodies_are_documented() -> None:
    async with client() as http:
        spec = (await http.get("/openapi.json")).json()

    components = spec["components"]["schemas"]
    for ref in _refs(spec):
        assert ref.removeprefix("#/components/schemas/") in components, ref
    body = spec["paths"]["/v1/prioritize"]["post"]["requestBody"]["content"]
    assert body["application/json"]["schema"]["required"] == ["pool_id", "month"]
    assert "multipart/form-data" in body
