from fastapi import APIRouter, status

from apps.api.dependencies import ContainerDep
from apps.api.errors import ApiError, ErrorCode
from apps.api.schemas.health import HealthResponse, ReadyResponse, VersionResponse
from apps.api.version import API_VERSION
from prioritizer.application.active_config import read_active_config
from prioritizer.application.errors import ConfigInvalid, ConfigNotFound, ConfigUnavailable

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(container: ContainerDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=API_VERSION,
        config_source=container.config_source,
        inputs_source=container.inputs_source,
    )


@router.get("/health/ready", response_model=ReadyResponse)
async def ready(container: ContainerDep) -> ReadyResponse:
    try:
        view = await container.query(read_active_config)
    except ConfigNotFound as exc:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE, ErrorCode.CONFIG_NOT_FOUND, str(exc)
        ) from exc
    except ConfigUnavailable as exc:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE, ErrorCode.CONFIG_UNAVAILABLE, str(exc)
        ) from exc
    except ConfigInvalid as exc:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.CONFIG_INVALID,
            "The active config is invalid",
            {"errors": list(exc.errors)},
        ) from exc
    return ReadyResponse(status="ready", config_version=view.config_version)


@router.get("/version", response_model=VersionResponse)
async def version() -> VersionResponse:
    return VersionResponse(version=API_VERSION)
