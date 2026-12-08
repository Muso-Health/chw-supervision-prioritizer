from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from apps.api.errors import install_error_handlers
from apps.api.routers import health, manifest, prioritize
from apps.api.version import API_VERSION
from config.container import Container

REQUEST_ID = "X-Request-Id"


def create_app(container: Container) -> FastAPI:
    app = FastAPI(title="CHW supervision prioritizer", version=API_VERSION, redirect_slashes=False)
    app.state.container = container
    install_error_handlers(app)

    @app.middleware("http")
    async def echo_request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        request_id = request.headers.get(REQUEST_ID)
        if request_id:
            response.headers[REQUEST_ID] = request_id[:200]
        return response

    app.include_router(health.router)
    app.include_router(prioritize.router)
    app.include_router(manifest.router)
    return app
