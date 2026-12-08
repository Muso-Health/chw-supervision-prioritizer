from httpx import ASGITransport, AsyncClient

from apps.api.app import create_app
from apps.api.version import API_VERSION
from config.container import Container
from config.settings import Settings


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
