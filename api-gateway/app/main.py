import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from strawberry.fastapi import GraphQLRouter

from app.config import RECOMMENDATIONS_SERVICE_URL
from app.messaging import SystemEventsConsumer, SystemState
from app.routes import router as health_router
from app.schema import schema

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _sync_warm_start(
    http_client: httpx.AsyncClient,
    system_state: SystemState,
) -> None:
    try:
        response = await http_client.get(
            f"{RECOMMENDATIONS_SERVICE_URL}/health",
            timeout=5.0,
        )
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict) and data.get("ready") is True:
                system_state.sync_from_recommender_health(True)
                logger.info(
                    "Warm start detected: recommendations-service is ready; "
                    "system state synchronized to READY."
                )
    except Exception as exc:
        logger.warning(
            "Could not synchronize warm-start state with recommendations-service: %s",
            exc,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    system_state = SystemState()
    http_client = httpx.AsyncClient(timeout=10.0)
    consumer = SystemEventsConsumer(system_state)

    app.state.system_state = system_state
    app.state.http_client = http_client

    await _sync_warm_start(http_client, system_state)
    consumer.start()

    try:
        yield
    finally:
        consumer.stop()
        await http_client.aclose()


async def get_graphql_context(request: Request) -> dict[str, Any]:
    return {
        "request": request,
        "http_client": request.app.state.http_client,
        "system_state": request.app.state.system_state,
    }


app = FastAPI(title="DCIC-Flix26 API Gateway", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)

graphql_app = GraphQLRouter(
    schema,
    context_getter=get_graphql_context,
    graphql_ide="graphiql",
)
app.include_router(graphql_app, prefix="/graphql")


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
