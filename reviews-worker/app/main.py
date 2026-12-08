"""Entry point and lifecycle management for reviews-worker."""

import logging
import signal
from types import FrameType

from app.config import settings
from app.database import ReviewDatabase
from app.messaging import ReviewsWorker


def _configure_logging() -> None:
    """Configure standard worker logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main() -> None:
    """Initialize dependencies, handle shutdown signals, and run the worker."""
    _configure_logging()
    logger = logging.getLogger(__name__)

    database = ReviewDatabase(
        mongo_uri=settings.mongo_uri,
        mongo_db=settings.mongo_db,
    )
    worker = ReviewsWorker(
        rabbitmq_url=settings.rabbitmq_url,
        database=database,
    )

    def _shutdown_handler(signum: int, _frame: FrameType | None) -> None:
        logger.info("Received signal %s; shutting down reviews-worker...", signum)
        worker.stop()

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)

    try:
        logger.info("Starting reviews-worker...")
        worker.run()
    finally:
        database.close()
        logger.info("reviews-worker stopped.")


if __name__ == "__main__":
    main()
