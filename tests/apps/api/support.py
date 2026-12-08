from datetime import UTC, datetime

from httpx import ASGITransport, AsyncClient

from apps.api.app import create_app
from config.container import Container
from config.settings import Settings
from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.synthetic import generate_rows

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
MONTH = "2026-11"
SYNTHETIC = generate_rows(seed=7, end=Month.parse(MONTH), months=12)
SITE = SYNTHETIC[0].placement.site_uuid
CREDENTIAL = "trial-secret"


class FixedClock:
    def now(self) -> datetime:
        return NOW


def client(settings: Settings | None = None) -> AsyncClient:
    container = Container.from_settings(settings or Settings())
    app = create_app(container.with_clock(FixedClock()))
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
