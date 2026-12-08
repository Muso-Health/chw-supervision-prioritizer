import json
import time
from collections.abc import Callable
from typing import Any

import httpx

from prioritizer.application.errors import ConfigUnavailable
from prioritizer.domain.config import PrioritizerConfig


class CatalogConfigProvider:
    """The catalog AI system's signed own_instructions; active = highest confirmed version."""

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
        profile = await self._get(f"/service/ai-systems/{self._slug}")
        confirmed = [
            entry["version"]
            for entry in profile.get("history", [])
            if isinstance(entry, dict) and entry.get("status") == "confirmed"
        ]
        if not confirmed:
            raise ConfigUnavailable(f"AI system {self._slug!r} has no confirmed version")
        version = max(confirmed)
        definition = await self._get(f"/service/ai-systems/{self._slug}/versions/{version}")
        instructions = definition.get("own_instructions")
        if not isinstance(instructions, str) or not instructions.strip():
            raise ConfigUnavailable(f"version {version} carries no own_instructions")
        try:
            data = json.loads(instructions)
        except json.JSONDecodeError as exc:
            raise ConfigUnavailable(f"own_instructions of version {version} is not JSON") from exc
        return PrioritizerConfig.from_mapping(data)

    async def _get(self, path: str) -> dict[str, Any]:
        try:
            response = await self._client.get(
                path, headers={"X-API-Key": self._api_key, "Accept": "application/json"}
            )
        except httpx.HTTPError as exc:
            raise ConfigUnavailable(f"catalog unreachable: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise ConfigUnavailable(f"catalog answered {response.status_code} for {path}")
        body = response.json()
        if not isinstance(body, dict):
            raise ConfigUnavailable(f"catalog answered a non-object for {path}")
        return body
