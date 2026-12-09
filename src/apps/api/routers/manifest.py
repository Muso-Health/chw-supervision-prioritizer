from typing import Any

from fastapi import APIRouter, Request

from apps.api.dependencies import ContainerDep
from apps.api.version import API_VERSION

router = APIRouter(tags=["catalog"])

PROMPT_REASON = (
    "deterministic tool; configuration governed via the catalog's signed configuration field"
)


def _base_url(container: ContainerDep, request: Request) -> str:
    configured = container.settings.public_base_url
    if configured:
        return configured.rstrip("/")
    return f"https://{request.headers.get('host', request.url.netloc)}"


@router.get("/.well-known/ai-system-manifest.json", summary="Public AI-system manifest")
async def manifest(request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "manifest_version": 1,
        "name": "CHW supervision prioritizer",
        "version": API_VERSION,
        "description": (
            "Ranks community health workers of a peer pool by predicted supervision priority, "
            "with per-criterion contributions."
        ),
        "capabilities": {
            "trial": {
                "endpoint": f"{_base_url(container, request)}/v1/prioritize",
                "input": "free_text",
                "output": "json",
                "credential_header": container.settings.trial_credential_header,
            },
            "prompt": {"mode": "none", "reason": PROMPT_REASON},
        },
    }
