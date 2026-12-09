import logging
from typing import Any, Callable, Optional

from fastapi import FastAPI
import uvicorn

from app.config import Settings, load_settings
from app.llm import LLMTranslationClient
from app.mcp_client import MCPClient
from app.routes import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


def create_app(
    settings: Optional[Settings] = None,
    mcp_client_factory: Optional[Callable[[str], Any]] = None,
    llm_client: Optional[LLMTranslationClient] = None,
) -> FastAPI:
    """Create the FastAPI application for translate-agent."""
    cfg = settings or load_settings()

    app = FastAPI(
        title="DCIC-Flix26 translate-agent",
        version="1.0.0",
    )
    app.state.settings = cfg
    app.state.mcp_client_factory = mcp_client_factory or MCPClient
    app.state.llm_client = llm_client or LLMTranslationClient(cfg)
    app.include_router(router)
    return app


app = create_app()


def main() -> None:
    cfg: Settings = app.state.settings
    uvicorn.run(app, host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    main()
