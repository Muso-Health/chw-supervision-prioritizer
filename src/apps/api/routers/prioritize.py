import hmac
import json
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Request, Response, status
from pydantic import ValidationError

from apps.api.contract import load_schema
from apps.api.dependencies import ContainerDep
from apps.api.errors import ApiError, ErrorCode
from apps.api.schemas.prioritize import (
    ContributionOut,
    HierarchyOut,
    PoolOut,
    PrioritizeOut,
    PrioritizeRequest,
    QueryOut,
    RankedChwOut,
    RankingUnitOut,
    SkippedChwOut,
)
from config.container import Container, build_compute_priority
from prioritizer.application.compute_priority.command import PrioritizeCommand
from prioritizer.application.compute_priority.response import PrioritizeResponse
from prioritizer.application.errors import (
    ConfigInvalid,
    ConfigNotFound,
    ConfigUnavailable,
    InputsUnavailable,
    InvalidRequest,
    PoolNotFound,
)

MAX_REQUEST_BYTES = 256 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024
# The catalog trial posts a `text` field: multipart with files, form-encoded without.
FORM_MEDIA = ("multipart/form-data", "application/x-www-form-urlencoded")

router = APIRouter(tags=["prioritize"])

_BODY = {k: v for k, v in load_schema("prioritize_request").items() if k not in ("$schema", "$id")}
_FORM = {
    "type": "object",
    "required": ["text"],
    "properties": {"text": {"type": "string", "description": "The JSON request"}},
}
_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": _BODY},
            "multipart/form-data": {"schema": _FORM},
            "application/x-www-form-urlencoded": {"schema": _FORM},
        },
    }
}


def _check_credential(container: Container, request: Request) -> None:
    expected = container.settings.trial_credential
    if expected is None:
        return
    given = request.headers.get(container.settings.trial_credential_header, "")
    if not hmac.compare_digest(given.encode(), expected.get_secret_value().encode()):
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, ErrorCode.NOT_AUTHENTICATED, "Missing or invalid key"
        )


async def _payload(request: Request) -> Any:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_REQUEST_BYTES:
        raise _too_large()
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media == "application/json":
        raw = await request.body()
        if len(raw) > MAX_REQUEST_BYTES:
            raise _too_large()
        return _json(raw.decode("utf-8", errors="replace"))
    if media in FORM_MEDIA:
        form = await request.form(max_files=0, max_fields=20, max_part_size=MAX_REQUEST_BYTES)
        text = form.get("text")
        if not isinstance(text, str):
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                ErrorCode.VALIDATION_FAILED,
                "A multipart request carries the JSON request in a `text` part",
            )
        return _json(text)
    raise ApiError(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        ErrorCode.UNSUPPORTED_MEDIA_TYPE,
        "Send application/json, or form data (multipart or urlencoded) with a `text` field",
    )


def _too_large() -> ApiError:
    return ApiError(
        status.HTTP_413_CONTENT_TOO_LARGE,
        ErrorCode.PAYLOAD_TOO_LARGE,
        f"The request exceeds {MAX_REQUEST_BYTES} bytes",
    )


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_FAILED,
            "The request is not valid JSON",
            {"schema": "/schema"},
        ) from exc


def _validated(payload: Any) -> PrioritizeRequest:
    try:
        return PrioritizeRequest.model_validate(payload)
    except ValidationError as exc:
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.VALIDATION_FAILED,
            "Invalid request",
            {"errors": errors, "schema": "/schema"},
        ) from exc


def _out(response: PrioritizeResponse) -> PrioritizeOut:
    return PrioritizeOut(
        query=QueryOut(
            month=response.month,
            pool=PoolOut(level=response.pool_level, id=response.pool_id),
            model=response.model,
            excluded_criteria=list(response.excluded_criteria),
            generated_at=response.generated_at,
            config_version=response.config_version,
        ),
        ranking=[
            RankedChwOut(
                chw_id=r.chw_id,
                chw_name=r.chw_name,
                ranking_unit=RankingUnitOut(id=r.ranking_unit_id, name=r.ranking_unit_name),
                rank=r.rank,
                priority_score=r.priority_score,
                flags=list(r.flags),
                contributions=[
                    ContributionOut(
                        criterion=c.criterion,
                        indicator_id=c.indicator_id,
                        slot=c.slot,
                        n=c.n,
                        weight=c.weight,
                        contribution=c.contribution,
                        breakdown=None if c.breakdown is None else dict(c.breakdown),
                    )
                    for c in r.contributions
                ],
                absent_criteria=list(r.absent_criteria),
                hierarchy=HierarchyOut(**asdict(r.hierarchy)),
            )
            for r in response.ranking
        ],
        skipped=[SkippedChwOut(chw_id=s.chw_id, reason=s.reason) for s in response.skipped],
    )


@router.post(
    "/v1/prioritize",
    response_model=PrioritizeOut,
    openapi_extra=_OPENAPI,
    summary="Predicted supervision-priority ranking of a pool of CHWs",
)
async def prioritize(request: Request, container: ContainerDep) -> Response:
    _check_credential(container, request)
    body = _validated(await _payload(request))
    command = PrioritizeCommand(
        pool_id=body.pool_id,
        month=body.month,
        model=body.model,
        excluded_criteria=tuple(body.excluded_criteria),
        chw_ids=None if body.chw_ids is None else tuple(body.chw_ids),
    )
    try:
        result = await container.call(build_compute_priority, command)
    except InvalidRequest as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT, ErrorCode.VALIDATION_FAILED, str(exc)
        ) from exc
    except PoolNotFound as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, ErrorCode.POOL_NOT_FOUND, str(exc)) from exc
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
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            ErrorCode.CONFIG_INVALID,
            "The active config is invalid",
            {"errors": list(exc.errors)},
        ) from exc
    except InputsUnavailable as exc:
        raise ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE, ErrorCode.INPUTS_UNAVAILABLE, str(exc)
        ) from exc
    content = _out(result).model_dump_json().encode()
    if len(content) > MAX_RESPONSE_BYTES:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            ErrorCode.RESPONSE_TOO_LARGE,
            "The ranking exceeds 1 MiB; narrow it with chw_ids",
        )
    return Response(content=content, media_type="application/json")


@router.get("/schema", summary="Input and output JSON Schemas (draft 2020-12)")
async def schemas() -> dict[str, Any]:
    return {
        "input": load_schema("prioritize_request"),
        "output": load_schema("prioritize_response"),
    }
