from fastapi import FastAPI

from apps.api.errors import install_error_handlers
from apps.api.routers import health
from apps.api.version import API_VERSION
from config.container import Container


def create_app(container: Container) -> FastAPI:
    app = FastAPI(title="CHW supervision prioritizer", version=API_VERSION)
    app.state.container = container
    install_error_handlers(app)
    app.include_router(health.router)
    return app
