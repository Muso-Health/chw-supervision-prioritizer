from typing import Any

import httpx
import pytest

from prioritizer.application.errors import ConfigNotFound, ConfigUnavailable
from prioritizer.domain.config import Normalization, PredictorModel
from prioritizer.domain.errors import InvalidConfig
from prioritizer.infrastructure.config.catalog_provider import CatalogConfigProvider

PATH = "/service/ai-systems/prioritizer/configuration"
CONFIGURATION: dict[str, Any] = {
    "config_version": "7",
    "peer_pool_level": "c20_health_area_uuid",
    "predictor": {"model": "ewma", "params": {"lambda": 0.3}},
    "components": [
        {
            "slot": "i1",
            "indicator_id": "chw-household-coverage",
            "criterion": "coverage",
            "weight": 0.5,
            "normalization": "percentile",
            "params": {"direction": "lower_is_need"},
        },
        {
            "slot": "i2",
            "indicator_id": "chw-task-timeliness",
            "criterion": "timeliness",
            "weight": 1,
            "normalization": "direct",
        },
    ],
}


def envelope(configuration: Any = CONFIGURATION, **extra: Any) -> dict[str, Any]:
    return (
        {"slug": "prioritizer", "version": 3, "archived": False}
        | extra
        | {"configuration": configuration}
    )


class FakeCatalog:
    def __init__(self, status: int = 200, body: Any = None) -> None:
        self.status = status
        self.body = envelope() if body is None else body
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path != PATH:
            return httpx.Response(404, json={"code": "NOT_FOUND", "message": "no route"})
        return httpx.Response(self.status, json=self.body)


def provider(catalog: FakeCatalog, **kwargs: Any) -> CatalogConfigProvider:
    client = httpx.AsyncClient(
        base_url="https://catalog.test", transport=httpx.MockTransport(catalog.handle)
    )
    return CatalogConfigProvider(client, slug="prioritizer", api_key="k-secret", **kwargs)


async def test_it_reads_the_service_configuration_endpoint_once_with_the_api_key() -> None:
    catalog = FakeCatalog()

    await provider(catalog).active()

    [request] = catalog.requests
    assert request.method == "GET"
    assert request.url.path == PATH
    assert request.headers["X-API-Key"] == "k-secret"
    assert request.headers["Accept"] == "application/json"


async def test_the_configuration_maps_onto_the_internal_config() -> None:
    config = await provider(FakeCatalog()).active()

    assert config.config_version == "7"
    assert config.peer_pool_level == "c20_health_area_uuid"
    assert config.predictor.model is PredictorModel.EWMA
    assert dict(config.predictor.params) == {"lambda": 0.3}
    first, second = config.components
    assert (first.slot, first.indicator_id, first.criterion) == (
        "i1",
        "chw-household-coverage",
        "coverage",
    )
    assert first.normalization is Normalization.PERCENTILE
    assert first.direction == "lower_is_need"
    assert second.normalization is Normalization.DIRECT
    assert (first.weight, second.weight) == (0.5, 1)


async def test_the_optional_fields_take_the_internal_defaults() -> None:
    minimal = {
        "config_version": "1",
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

    config = await provider(FakeCatalog(body=envelope(minimal))).active()

    assert config.peer_pool_level == "c10_site_uuid"
    assert config.predictor.model is PredictorModel.NAIVE


async def test_without_config_version_the_catalog_version_is_used() -> None:
    unversioned = {k: v for k, v in CONFIGURATION.items() if k != "config_version"}

    config = await provider(FakeCatalog(body=envelope(unversioned))).active()

    assert config.config_version == "3"


async def test_fields_outside_the_contract_are_dropped_by_the_mapping() -> None:
    extra = CONFIGURATION | {"ui_hint": "x"}

    config = await provider(FakeCatalog(body=envelope(extra))).active()

    assert config.config_version == "7"


async def test_no_confirmed_configuration_is_a_typed_not_found() -> None:
    catalog = FakeCatalog(
        404, {"code": "AI_SYSTEM_CONFIGURATION_NOT_FOUND", "message": "nothing confirmed"}
    )

    with pytest.raises(ConfigNotFound, match="no confirmed configuration") as caught:
        await provider(catalog).active()
    assert isinstance(caught.value, ConfigUnavailable)
    assert "AI_SYSTEM_CONFIGURATION_NOT_FOUND" in str(caught.value)


async def test_an_envelope_for_another_ai_system_is_unavailable() -> None:
    with pytest.raises(ConfigUnavailable, match="slug"):
        await provider(FakeCatalog(body=envelope(slug="other"))).active()


@pytest.mark.parametrize("configuration", [None, "{}", [], 3])
async def test_an_envelope_without_a_configuration_object_is_unavailable(
    configuration: Any,
) -> None:
    with pytest.raises(ConfigUnavailable, match="configuration"):
        await provider(FakeCatalog(body=envelope(configuration))).active()


async def test_a_body_that_is_not_an_object_is_unavailable() -> None:
    with pytest.raises(ConfigUnavailable):
        await provider(FakeCatalog(body=[1])).active()


async def test_a_configuration_that_breaks_the_config_rules_is_invalid() -> None:
    broken = {"config_version": "1", "components": []}
    with pytest.raises(InvalidConfig):
        await provider(FakeCatalog(body=envelope(broken))).active()


async def test_a_configuration_that_reuses_a_slot_is_invalid_and_never_served() -> None:
    first = CONFIGURATION["components"][0]
    reused = CONFIGURATION | {"components": [first, first | {"criterion": "coverage_bis"}]}
    with pytest.raises(InvalidConfig) as caught:
        await provider(FakeCatalog(body=envelope(reused))).active()

    assert any("duplicate slot 'i1'" in e for e in caught.value.errors)


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refused_credential_is_unavailable_and_never_shows_the_key(status: int) -> None:
    catalog = FakeCatalog(status, {"code": "FORBIDDEN", "message": "no"})

    with pytest.raises(ConfigUnavailable) as caught:
        await provider(catalog).active()

    assert not isinstance(caught.value, ConfigNotFound)
    assert str(status) in str(caught.value)
    assert "READ_AI_SYSTEM_CONFIGURATIONS" in str(caught.value)
    assert "k-secret" not in str(caught.value)


async def test_a_server_error_is_unavailable() -> None:
    with pytest.raises(ConfigUnavailable, match="500"):
        await provider(FakeCatalog(500, {"code": "X", "message": "boom"})).active()


async def test_a_body_that_is_not_json_is_unavailable() -> None:
    def text(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>")

    client = httpx.AsyncClient(base_url="https://catalog.test", transport=httpx.MockTransport(text))
    with pytest.raises(ConfigUnavailable, match="JSON"):
        await CatalogConfigProvider(client, slug="prioritizer", api_key="k").active()


async def test_a_transport_failure_is_unavailable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    client = httpx.AsyncClient(base_url="https://catalog.test", transport=httpx.MockTransport(boom))
    with pytest.raises(ConfigUnavailable, match="unreachable"):
        await CatalogConfigProvider(client, slug="prioritizer", api_key="k").active()


async def test_the_config_is_cached_for_the_configured_time() -> None:
    catalog = FakeCatalog()
    now = [100.0]
    cached = provider(catalog, cache_seconds=60, monotonic=lambda: now[0])

    await cached.active()
    await cached.active()
    assert len(catalog.requests) == 1
    now[0] = 161.0
    await cached.active()
    assert len(catalog.requests) == 2
