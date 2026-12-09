from contextlib import asynccontextmanager
import logging
import threading
from typing import Any

from fastapi import FastAPI
import uvicorn

from app.database import (
    close_db,
    fetch_all_movies,
    fetch_all_reviews,
    is_data_cleaned,
    mark_indexing_if_ready,
    mark_recommender_ready,
)
from app.messaging import EventConsumer, publish_recommender_ready
from app.recommender import engine
from app.routes import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def rebuild_and_notify() -> None:
    movies = fetch_all_movies()
    reviews = fetch_all_reviews()
    engine.build_index(movies, reviews)
    mark_recommender_ready()
    try:
        publish_recommender_ready()
    except Exception as exc:
        logger.error("Failed to publish recommender.ready event: %s", exc)


def handle_review_persisted(payload: dict[str, Any]) -> None:
    user_id = payload.get("user_id")
    movie_id = payload.get("movie_id")
    rating = payload.get("rating")
    updated = engine.update_user_review(user_id, movie_id, rating)
    if updated:
        logger.debug("Updated in-memory review for user=%s movie=%s", user_id, movie_id)


def _startup_bootstrap() -> None:
    try:
        if is_data_cleaned():
            logger.info("Detected system_status.cleaned=true on startup; building index")
            rebuild_and_notify()
        else:
            logger.info("Data not cleaned yet; waiting for data.cleaned event")
    except Exception as exc:
        logger.exception("Error during startup bootstrap: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        if mark_indexing_if_ready():
            logger.info(
                "Warm start detected (system_status=READY); switched state to INDEXING"
            )
    except Exception as exc:
        logger.exception("Error checking system_status on startup: %s", exc)

    consumer = EventConsumer(
        on_data_cleaned=rebuild_and_notify,
        on_review_persisted=handle_review_persisted,
    )
    consumer.start()

    bootstrap_thread = threading.Thread(
        target=_startup_bootstrap,
        name="recommender-bootstrap",
        daemon=True,
    )
    bootstrap_thread.start()

    try:
        yield
    finally:
        consumer.stop()
        close_db()


app = FastAPI(title="DCIC-Flix26 Recommendations Service", lifespan=lifespan)
app.include_router(router)


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8003)
