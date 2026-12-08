from pathlib import Path

from httpx import ASGITransport, AsyncClient

from apps.api.app import create_app
from apps.api.version import API_VERSION
from config.container import Container
from config.settings import Settings
from tests.apps.api.support import client_without_confirmed_config


def client(settings: Settings | None = None) -> AsyncClient:
    app = create_app(Container.from_settings(settings or Settings()))
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_health_reports_version_and_config_source() -> None:
    async with client() as http:
        response = await http.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == API_VERSION
    assert body["config_source"] == "file"
    assert body["inputs_source"] == "fake"


async def test_version() -> None:
    async with client() as http:
        response = await http.get("/version")
    assert response.json() == {"version": API_VERSION}


async def test_unknown_route_carries_the_error_body() -> None:
    async with client() as http:
        response = await http.get("/nope")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"
    assert "message" in response.json()


async def test_ready_when_the_config_loads() -> None:
    async with client() as http:
        response = await http.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "config_version": "1"}


async def test_not_ready_when_the_config_cannot_load() -> None:
    async with client(Settings(config_path=Path("does-not-exist.json"))) as http:
        response = await http.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["code"] == "CONFIG_UNAVAILABLE"


async def test_not_ready_without_a_confirmed_catalog_config() -> None:
    async with client_without_confirmed_config() as http:
        response = await http.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["code"] == "CONFIG_NOT_FOUND"


async def test_not_ready_when_the_config_is_invalid(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text('{"config_version": "1", "components": []}')
    async with client(Settings(config_path=path)) as http:
        response = await http.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["code"] == "CONFIG_INVALID"
    assert response.json()["details"]["errors"]
