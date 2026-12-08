import json
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from prioritizer.application.errors import ConfigNotFound, ConfigUnavailable
from prioritizer.domain.config import PrioritizerConfig

CONFIG_KEYS = ("config_version", "peer_pool_level", "predictor", "components")
PREDICTOR_KEYS = ("model", "params")
COMPONENT_KEYS = ("slot", "indicator_id", "criterion", "weight", "normalization", "params")
CAPABILITY = "READ_AI_SYSTEM_CONFIGURATIONS"


class CatalogConfigProvider:
    """The configuration of the catalog AI system's last confirmed version, read through
    `GET /service/ai-systems/{slug}/configuration` with the service API key."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        slug: str,
        api_key: str,
        cache_seconds: float = 0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._slug = slug
        self._api_key = api_key
        self._cache_seconds = cache_seconds
        self._monotonic = monotonic
        self._cached: tuple[float, PrioritizerConfig] | None = None

    async def active(self) -> PrioritizerConfig:
        now = self._monotonic()
        if self._cached is not None and now - self._cached[0] < self._cache_seconds:
            return self._cached[1]
        config = await self._fetch()
        self._cached = (now, config)
        return config

    async def _fetch(self) -> PrioritizerConfig:
        path = f"/service/ai-systems/{self._slug}/configuration"
        try:
            response = await self._client.get(
                path, headers={"X-API-Key": self._api_key, "Accept": "application/json"}
            )
        except httpx.HTTPError as exc:
            raise ConfigUnavailable(f"catalog unreachable: {type(exc).__name__}") from exc
        if response.status_code == 404:
            raise ConfigNotFound(
                f"AI system {self._slug!r} has no confirmed configuration "
                f"(catalog {_error_code(response)})"
            )
        if response.status_code in (401, 403):
            raise ConfigUnavailable(
                f"catalog answered {response.status_code} for {path}: the service API key "
                f"needs the {CAPABILITY} capability"
            )
        if response.status_code != 200:
            raise ConfigUnavailable(f"catalog answered {response.status_code} for {path}")
        return PrioritizerConfig.from_mapping(self._configuration(_json(response, path)))

    def _configuration(self, envelope: Any) -> dict[str, Any]:
        if not isinstance(envelope, Mapping):
            raise ConfigUnavailable("catalog configuration envelope is not an object")
        if envelope.get("slug") != self._slug:
            raise ConfigUnavailable(
                f"catalog configuration envelope is for slug {envelope.get('slug')!r}, "
                f"not {self._slug!r}"
            )
        configuration = envelope.get("configuration")
        if not isinstance(configuration, Mapping):
            raise ConfigUnavailable("catalog envelope carries no configuration object")
        return to_internal(configuration, catalog_version=envelope.get("version"))


def to_internal(configuration: Mapping[str, Any], *, catalog_version: Any) -> dict[str, Any]:
    """Maps the catalog configuration onto the mapping `PrioritizerConfig.from_mapping` reads.
    The shapes match field for field; only contract fields pass, and a configuration without
    `config_version` takes the catalog version number."""
    mapped = _pick(configuration, CONFIG_KEYS)
    if "config_version" not in mapped and catalog_version is not None:
        mapped["config_version"] = str(catalog_version)
    predictor = mapped.get("predictor")
    if isinstance(predictor, Mapping):
        mapped["predictor"] = _pick(predictor, PREDICTOR_KEYS)
    components = mapped.get("components")
    if isinstance(components, list):
        mapped["components"] = [
            _pick(c, COMPONENT_KEYS) if isinstance(c, Mapping) else c for c in components
        ]
    return mapped


def _pick(source: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: source[key] for key in keys if key in source}


def _json(response: httpx.Response, path: str) -> Any:
    try:
        return response.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ConfigUnavailable(f"catalog answered a body that is not JSON for {path}") from exc


def _error_code(response: httpx.Response) -> str:
    try:
        body = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return "404"
    code = body.get("code") if isinstance(body, dict) else None
    return str(code) if code else "404"
