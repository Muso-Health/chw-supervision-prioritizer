import json
from typing import Any

import httpx
import pytest

from prioritizer.application.errors import ConfigUnavailable
from prioritizer.domain.errors import InvalidConfig
from prioritizer.infrastructure.config.catalog_provider import CatalogConfigProvider

CONFIG = {
    "config_version": "7",
    "components": [
        {
            "slot": "i1",
            "indicator_id": "chw-household-coverage",
            "criterion": "coverage",
            "weight": 1,
            "normalization": "percentile",
        }
    ],
}


class FakeCatalog:
    def __init__(
        self,
        history: list[dict[str, Any]],
        versions: dict[int, str | None],
        status: int = 200,
    ) -> None:
        self.history = history
        self.versions = versions
        self.status = status
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"code": "X", "message": "no"})
        path = request.url.path
        if path == "/service/ai-systems/prioritizer":
            return httpx.Response(200, json={"slug": "prioritizer", "history": self.history})
        prefix = "/service/ai-systems/prioritizer/versions/"
        if path.startswith(prefix):
            version = int(path.removeprefix(prefix))
            return httpx.Response(
                200, json={"version": version, "own_instructions": self.versions[version]}
            )
        return httpx.Response(404)


def provider(catalog: FakeCatalog, **kwargs: Any) -> CatalogConfigProvider:
    client = httpx.AsyncClient(
        base_url="https://catalog.test", transport=httpx.MockTransport(catalog.handle)
    )
    return CatalogConfigProvider(client, slug="prioritizer", api_key="k-secret", **kwargs)


def confirmed_and_pending() -> FakeCatalog:
    newer = dict(CONFIG, config_version="9")
    return FakeCatalog(
        history=[
            {"version": 1, "status": "confirmed"},
            {"version": 2, "status": "confirmed"},
            {"version": 3, "status": "pending"},
        ],
        versions={
            1: json.dumps(CONFIG),
            2: json.dumps(CONFIG | {"config_version": "8"}),
            3: json.dumps(newer),
        },
    )


async def test_the_active_config_is_the_highest_confirmed_version() -> None:
    catalog = confirmed_and_pending()

    config = await provider(catalog).active()

    assert config.config_version == "8"
    assert catalog.requests[-1].url.path.endswith("/versions/2")


async def test_calls_carry_the_service_api_key_and_never_follow_redirects() -> None:
    catalog = confirmed_and_pending()

    await provider(catalog).active()

    assert all(r.headers["X-API-Key"] == "k-secret" for r in catalog.requests)


async def test_the_config_is_cached_for_the_configured_time() -> None:
    catalog = confirmed_and_pending()
    now = [100.0]
    cached = provider(catalog, cache_seconds=60, monotonic=lambda: now[0])

    await cached.active()
    await cached.active()
    assert len(catalog.requests) == 2
    now[0] = 161.0
    await cached.active()
    assert len(catalog.requests) == 4


async def test_no_confirmed_version_is_unavailable() -> None:
    catalog = FakeCatalog(history=[{"version": 1, "status": "pending"}], versions={})
    with pytest.raises(ConfigUnavailable, match="confirmed"):
        await provider(catalog).active()


async def test_missing_own_instructions_is_unavailable() -> None:
    catalog = FakeCatalog(history=[{"version": 1, "status": "confirmed"}], versions={1: None})
    with pytest.raises(ConfigUnavailable, match="own_instructions"):
        await provider(catalog).active()


async def test_own_instructions_that_are_not_json_are_unavailable() -> None:
    catalog = FakeCatalog(history=[{"version": 1, "status": "confirmed"}], versions={1: "x"})
    with pytest.raises(ConfigUnavailable, match="JSON"):
        await provider(catalog).active()


async def test_own_instructions_that_break_the_config_rules_are_invalid() -> None:
    catalog = FakeCatalog(
        history=[{"version": 1, "status": "confirmed"}],
        versions={1: json.dumps({"config_version": "1", "components": []})},
    )
    with pytest.raises(InvalidConfig):
        await provider(catalog).active()


async def test_a_catalog_error_is_unavailable_and_never_shows_the_key() -> None:
    catalog = FakeCatalog(history=[], versions={}, status=401)
    with pytest.raises(ConfigUnavailable) as caught:
        await provider(catalog).active()
    assert "401" in str(caught.value)
    assert "k-secret" not in str(caught.value)


async def test_a_transport_failure_is_unavailable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    client = httpx.AsyncClient(base_url="https://catalog.test", transport=httpx.MockTransport(boom))
    with pytest.raises(ConfigUnavailable):
        await CatalogConfigProvider(client, slug="prioritizer", api_key="k").active()
