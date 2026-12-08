from fastapi import APIRouter

from apps.api.dependencies import ContainerDep
from apps.api.schemas.health import HealthResponse, VersionResponse
from apps.api.version import API_VERSION

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(container: ContainerDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=API_VERSION,
        config_source=container.config_source,
        inputs_source=container.inputs_source,
    )


@router.get("/version", response_model=VersionResponse)
async def version() -> VersionResponse:
    return VersionResponse(version=API_VERSION)
