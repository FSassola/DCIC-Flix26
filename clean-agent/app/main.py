import asyncio
from contextlib import asynccontextmanager
import logging
from typing import Callable, Optional

from fastapi import FastAPI
from pymongo.database import Database
import uvicorn

from app.cleaner import CleaningRuntimeState, run_cleaning_pipeline
from app.config import Settings, load_settings
from app.database import close_database, get_database, system_status_collection
from app.routes import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def create_app(
    settings: Optional[Settings] = None,
    db_provider: Optional[Callable[[], Database]] = None,
    auto_start_cleaning: bool = True,
) -> FastAPI:
    """Create the FastAPI application for clean-agent."""
    cfg = settings or load_settings()
    provider = db_provider or (lambda: get_database(cfg))
    runtime_state = CleaningRuntimeState()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        bg_task: Optional[asyncio.Task] = None
        if auto_start_cleaning:
            db = provider()
            status_doc = system_status_collection(db).find_one({"_id": "global"})
            if status_doc and status_doc.get("cleaned") is True:
                logger.info(
                    "Warm start detected (system_status.cleaned == true); skipping background cleaning."
                )
            else:
                bg_task = asyncio.create_task(
                    run_cleaning_pipeline(db, cfg, runtime_state)
                )
                app.state.cleaning_task = bg_task
        try:
            yield
        finally:
            if bg_task is not None and not bg_task.done():
                bg_task.cancel()
                try:
                    await bg_task
                except asyncio.CancelledError:
                    pass
            if db_provider is None:
                close_database()

    app = FastAPI(
        title="DCIC-Flix26 clean-agent",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.db_provider = provider
    app.state.runtime_state = runtime_state
    app.state.cleaning_task = None
    app.include_router(router)
    return app


app = create_app()


def main() -> None:
    cfg: Settings = app.state.settings
    uvicorn.run(app, host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    main()
