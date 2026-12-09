import asyncio
from typing import Any

import httpx
from fastapi import APIRouter, Request

from app.config import (
    CATALOG_SERVICE_URL,
    CLEAN_AGENT_URL,
    RECOMMENDATIONS_SERVICE_URL,
    REVIEWS_SERVICE_URL,
    TRANSLATE_AGENT_URL,
)
from app.messaging import SystemState

router = APIRouter()


async def _check_service_health(
    http_client: httpx.AsyncClient,
    url: str,
) -> dict[str, Any]:
    try:
        response = await http_client.get(f"{url}/health", timeout=3.0)
        if response.status_code == 200:
            try:
                details = response.json()
            except Exception:
                details = None
            return {"status": "ok", "details": details}
        return {"status": "unhealthy", "status_code": response.status_code}
    except httpx.TimeoutException:
        return {"status": "timeout"}
    except httpx.RequestError as exc:
        return {"status": "unreachable", "error": str(exc)}


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    http_client: httpx.AsyncClient = request.app.state.http_client
    system_state: SystemState = request.app.state.system_state

    (
        catalog_health,
        reviews_health,
        recommendations_health,
        clean_health,
        translate_health,
    ) = await asyncio.gather(
        _check_service_health(http_client, CATALOG_SERVICE_URL),
        _check_service_health(http_client, REVIEWS_SERVICE_URL),
        _check_service_health(http_client, RECOMMENDATIONS_SERVICE_URL),
        _check_service_health(http_client, CLEAN_AGENT_URL),
        _check_service_health(http_client, TRANSLATE_AGENT_URL),
    )

    return {
        "status": "ok",
        "events": system_state.snapshot(),
        "services": {
            "catalog": catalog_health,
            "reviews": reviews_health,
            "recommendations": recommendations_health,
            "clean_agent": clean_health,
            "translate_agent": translate_health,
        },
    }
