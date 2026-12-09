"""RabbitMQ consumer, message validation, and event publishing for reviews-worker."""

from dataclasses import dataclass
import json
import logging
import time
from typing import Any

from bson import ObjectId
import pika
from pika.adapters.blocking_connection import BlockingChannel
from pika.exceptions import AMQPError
from pymongo.errors import PyMongoError

from app.database import ReviewDatabase

logger = logging.getLogger(__name__)

REVIEWS_QUEUE = "user.reviews"
SYSTEM_EVENTS_EXCHANGE = "system.events"
REVIEW_PERSISTED_ROUTING_KEY = "review.persisted"
RECONNECT_DELAY_SECONDS = 5.0


class InvalidReviewMessageError(ValueError):
    """Raised when an incoming review message violates the expected contract."""


@dataclass(frozen=True)
class ValidatedReview:
    """Validated payload extracted from a user.reviews message."""

    movie_id: ObjectId
    user_id: str
    rating: int
    comment: str
    user_name: str | None = None
    user_email: str | None = None


def _parse_optional_str(payload: dict[str, Any], field: str) -> str | None:
    """Return a stripped string if present and non-empty, None if omitted/null/blank."""
    value = payload.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidReviewMessageError(f"Field {field!r} must be a string when provided.")
    stripped = value.strip()
    return stripped or None


def parse_and_validate_review(body: bytes) -> ValidatedReview:
    """Decode and validate an incoming RabbitMQ review message."""
    try:
        raw_text = body.decode("utf-8")
        payload = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidReviewMessageError(f"Malformed JSON payload: {exc}") from exc

    if not isinstance(payload, dict):
        raise InvalidReviewMessageError("Message payload must be a JSON object.")

    raw_movie_id = payload.get("movie_id")
    if not isinstance(raw_movie_id, str) or not raw_movie_id.strip():
        raise InvalidReviewMessageError("Field 'movie_id' must be a non-empty string.")
    movie_id_str = raw_movie_id.strip()
    if not ObjectId.is_valid(movie_id_str):
        raise InvalidReviewMessageError(f"Field 'movie_id' is not a valid ObjectId: {movie_id_str!r}.")

    raw_user_id = payload.get("user_id")
    if not isinstance(raw_user_id, str) or not raw_user_id.strip():
        raise InvalidReviewMessageError("Field 'user_id' must be a non-empty string.")
    user_id = raw_user_id.strip()

    rating = payload.get("rating")
    # bool is a subclass of int in Python, so reject booleans explicitly.
    if isinstance(rating, bool) or not isinstance(rating, int) or not (1 <= rating <= 5):
        raise InvalidReviewMessageError("Field 'rating' must be an integer between 1 and 5.")

    raw_comment = payload.get("comment")
    if raw_comment is None:
        comment = ""
    elif isinstance(raw_comment, str):
        comment = raw_comment.strip()
    else:
        raise InvalidReviewMessageError("Field 'comment' must be a string or null.")

    user_name = _parse_optional_str(payload, "user_name") or _parse_optional_str(payload, "name")
    user_email = _parse_optional_str(payload, "user_email") or _parse_optional_str(payload, "email")

    return ValidatedReview(
        movie_id=ObjectId(movie_id_str),
        user_id=user_id,
        rating=rating,
        comment=comment,
        user_name=user_name,
        user_email=user_email,
    )


class ReviewsWorker:
    """Consumes user.reviews messages, persists reviews, and emits review.persisted."""

    def __init__(self, rabbitmq_url: str, database: ReviewDatabase) -> None:
        self._rabbitmq_url = rabbitmq_url
        self._database = database
        self._connection: pika.BlockingConnection | None = None
        self._channel: BlockingChannel | None = None
        self._stopping = False

    def _setup_topology(self, channel: BlockingChannel) -> None:
        """Declare required durable RabbitMQ exchange, queue, and QoS."""
        channel.exchange_declare(
            exchange=SYSTEM_EVENTS_EXCHANGE,
            exchange_type="topic",
            durable=True,
        )
        channel.queue_declare(queue=REVIEWS_QUEUE, durable=True)
        channel.basic_qos(prefetch_count=1)

    def _publish_review_persisted(
        self,
        channel: BlockingChannel,
        saved_review: dict[str, Any],
    ) -> None:
        """Publish review.persisted event to the durable topic exchange."""
        event = {
            "event": REVIEW_PERSISTED_ROUTING_KEY,
            "review_id": str(saved_review["_id"]),
            "movie_id": str(saved_review["movie_id"]),
            "user_id": saved_review["user_id"],
            "rating": saved_review["rating"],
            "date": saved_review["date"].isoformat(),
        }
        channel.basic_publish(
            exchange=SYSTEM_EVENTS_EXCHANGE,
            routing_key=REVIEW_PERSISTED_ROUTING_KEY,
            body=json.dumps(event),
            properties=pika.BasicProperties(
                delivery_mode=pika.DeliveryMode.Persistent,
                content_type="application/json",
            ),
        )

    def _handle_message(
        self,
        channel: BlockingChannel,
        method: pika.spec.Basic.Deliver,
        _properties: pika.spec.BasicProperties,
        body: bytes,
    ) -> None:
        """Validate, persist, emit event, and manually acknowledge each review."""
        try:
            review = parse_and_validate_review(body)
        except InvalidReviewMessageError as exc:
            logger.error(
                "Invalid review message discarded (delivery_tag=%s): %s | payload=%r",
                method.delivery_tag,
                exc,
                body[:500],
            )
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
            return

        try:
            saved_review = self._database.upsert_review(
                movie_id=review.movie_id,
                user_id=review.user_id,
                rating=review.rating,
                comment=review.comment,
                user_name=review.user_name,
                user_email=review.user_email,
            )
            self._publish_review_persisted(channel, saved_review)
        except PyMongoError:
            logger.exception(
                "MongoDB failure while persisting review (movie_id=%s, user_id=%s); requeuing.",
                review.movie_id,
                review.user_id,
            )
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
            if channel.connection.is_open:
                channel.connection.sleep(1.0)
            return
        except AMQPError:
            logger.exception(
                "RabbitMQ failure while publishing %s event (movie_id=%s, user_id=%s).",
                REVIEW_PERSISTED_ROUTING_KEY,
                review.movie_id,
                review.user_id,
            )
            raise

        channel.basic_ack(delivery_tag=method.delivery_tag)
        logger.info(
            "Persisted review %s (movie_id=%s, user_id=%s, rating=%s) and published %s.",
            saved_review["_id"],
            saved_review["movie_id"],
            saved_review["user_id"],
            saved_review["rating"],
            REVIEW_PERSISTED_ROUTING_KEY,
        )

    def _close_connection(self) -> None:
        """Close active RabbitMQ channel and connection if open."""
        if self._connection is not None and self._connection.is_open:
            try:
                self._connection.close()
            except AMQPError:
                logger.debug("Ignoring AMQP error during connection close.", exc_info=True)
        self._channel = None
        self._connection = None

    def _stop_channel(self) -> None:
        """Stop consuming from inside the connection's I/O loop."""
        if self._channel is not None and self._channel.is_open:
            self._channel.stop_consuming()

    def stop(self) -> None:
        """Signal the worker to stop consuming gracefully."""
        self._stopping = True
        if self._connection is not None and self._connection.is_open:
            self._connection.add_callback_threadsafe(self._stop_channel)

    def run(self) -> None:
        """Connect to RabbitMQ and consume user.reviews with automatic reconnect."""
        parameters = pika.URLParameters(self._rabbitmq_url)
        while not self._stopping:
            try:
                logger.info("Connecting to RabbitMQ...")
                self._connection = pika.BlockingConnection(parameters)
                self._channel = self._connection.channel()
                self._setup_topology(self._channel)
                self._channel.basic_consume(
                    queue=REVIEWS_QUEUE,
                    on_message_callback=self._handle_message,
                    auto_ack=False,
                )
                logger.info("Listening on queue %r...", REVIEWS_QUEUE)
                self._channel.start_consuming()
            except AMQPError:
                if self._stopping:
                    break
                logger.exception(
                    "RabbitMQ connection lost; reconnecting in %s seconds.",
                    RECONNECT_DELAY_SECONDS,
                )
                time.sleep(RECONNECT_DELAY_SECONDS)
            finally:
                self._close_connection()
