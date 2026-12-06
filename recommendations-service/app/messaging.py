from collections.abc import Callable
from datetime import datetime, timezone
import json
import logging
import threading
from typing import Any

import pika

from app.config import RABBITMQ_URL

logger = logging.getLogger(__name__)

SYSTEM_EVENTS_EXCHANGE = "system.events"
QUEUE_NAME = "recommendations.events"
ROUTING_KEY_DATA_CLEANED = "data.cleaned"
ROUTING_KEY_REVIEW_PERSISTED = "review.persisted"
ROUTING_KEY_RECOMMENDER_READY = "recommender.ready"


def _build_parameters() -> pika.URLParameters:
    params = pika.URLParameters(RABBITMQ_URL)
    params.heartbeat = 300
    params.blocked_connection_timeout = 300
    return params


def publish_recommender_ready() -> None:
    connection = pika.BlockingConnection(_build_parameters())
    try:
        channel = connection.channel()
        channel.exchange_declare(
            exchange=SYSTEM_EVENTS_EXCHANGE,
            exchange_type="topic",
            durable=True,
        )
        payload = json.dumps(
            {
                "event": ROUTING_KEY_RECOMMENDER_READY,
                "state": "READY",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        channel.basic_publish(
            exchange=SYSTEM_EVENTS_EXCHANGE,
            routing_key=ROUTING_KEY_RECOMMENDER_READY,
            body=payload.encode("utf-8"),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
            ),
        )
        logger.info("Published %s event to %s", ROUTING_KEY_RECOMMENDER_READY, SYSTEM_EVENTS_EXCHANGE)
    finally:
        if connection.is_open:
            connection.close()


class EventConsumer:
    def __init__(
        self,
        on_data_cleaned: Callable[[], None],
        on_review_persisted: Callable[[dict[str, Any]], None],
    ) -> None:
        self._on_data_cleaned = on_data_cleaned
        self._on_review_persisted = on_review_persisted
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._connection: pika.BlockingConnection | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="rabbitmq-consumer",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        conn = self._connection
        if conn is not None and conn.is_open:
            try:
                conn.add_callback_threadsafe(conn.close)
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _run(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            try:
                connection = pika.BlockingConnection(_build_parameters())
                self._connection = connection
                channel = connection.channel()
                channel.exchange_declare(
                    exchange=SYSTEM_EVENTS_EXCHANGE,
                    exchange_type="topic",
                    durable=True,
                )
                channel.queue_declare(queue=QUEUE_NAME, durable=True)
                channel.queue_bind(
                    exchange=SYSTEM_EVENTS_EXCHANGE,
                    queue=QUEUE_NAME,
                    routing_key=ROUTING_KEY_DATA_CLEANED,
                )
                channel.queue_bind(
                    exchange=SYSTEM_EVENTS_EXCHANGE,
                    queue=QUEUE_NAME,
                    routing_key=ROUTING_KEY_REVIEW_PERSISTED,
                )
                channel.basic_qos(prefetch_count=1)
                channel.basic_consume(
                    queue=QUEUE_NAME,
                    on_message_callback=self._handle_message,
                    auto_ack=False,
                )

                logger.info(
                    "Listening on RabbitMQ queue '%s' (%s, %s)",
                    QUEUE_NAME,
                    ROUTING_KEY_DATA_CLEANED,
                    ROUTING_KEY_REVIEW_PERSISTED,
                )
                backoff = 1.0
                channel.start_consuming()
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                logger.warning("RabbitMQ consumer error (%s); reconnecting in %.1fs", exc, backoff)
                self._stop_event.wait(backoff)
                backoff = min(backoff * 2.0, 10.0)
            finally:
                self._connection = None

    def _handle_message(
        self,
        channel: pika.adapters.blocking_connection.BlockingChannel,
        method: pika.spec.Basic.Deliver,
        _properties: pika.spec.BasicProperties,
        body: bytes,
    ) -> None:
        routing_key = method.routing_key
        try:
            if routing_key == ROUTING_KEY_DATA_CLEANED:
                logger.info("Received %s event; rebuilding recommendation index", routing_key)
                self._on_data_cleaned()
                channel.basic_ack(delivery_tag=method.delivery_tag)
            elif routing_key == ROUTING_KEY_REVIEW_PERSISTED:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("Expected JSON object payload")
                self._on_review_persisted(payload)
                channel.basic_ack(delivery_tag=method.delivery_tag)
            else:
                logger.warning("Ignoring unexpected routing key: %s", routing_key)
                channel.basic_ack(delivery_tag=method.delivery_tag)
        except (ValueError, UnicodeDecodeError) as exc:
            logger.error("Invalid payload for %s (%s); discarding message", routing_key, exc)
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        except Exception as exc:
            logger.exception("Error processing %s: %s", routing_key, exc)
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
