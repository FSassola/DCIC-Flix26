import json
import logging
import threading
from typing import Any

import pika

from app.config import RABBITMQ_URL

logger = logging.getLogger(__name__)

SYSTEM_EVENTS_EXCHANGE = "system.events"
GATEWAY_EVENTS_QUEUE = "gateway.system.events"
USER_REVIEWS_QUEUE = "user.reviews"
ROUTING_KEY_DATA_CLEANED = "data.cleaned"
ROUTING_KEY_RECOMMENDER_READY = "recommender.ready"


class SystemState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data_cleaned = False
        self._recommender_ready = False

    @property
    def data_cleaned(self) -> bool:
        with self._lock:
            return self._data_cleaned

    @property
    def recommender_ready(self) -> bool:
        with self._lock:
            return self._recommender_ready

    @property
    def ready(self) -> bool:
        with self._lock:
            return self._data_cleaned and self._recommender_ready

    @property
    def state(self) -> str:
        with self._lock:
            if self._data_cleaned and self._recommender_ready:
                return "READY"
            if self._data_cleaned:
                return "INDEXING"
            return "CLEANING"

    def mark_data_cleaned(self) -> None:
        with self._lock:
            self._data_cleaned = True

    def mark_recommender_ready(self) -> None:
        with self._lock:
            self._recommender_ready = True

    def sync_from_recommender_health(self, ready: bool) -> None:
        if ready:
            with self._lock:
                self._data_cleaned = True
                self._recommender_ready = True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            is_ready = self._data_cleaned and self._recommender_ready
            if is_ready:
                current_state = "READY"
            elif self._data_cleaned:
                current_state = "INDEXING"
            else:
                current_state = "CLEANING"
            return {
                "state": current_state,
                "ready": is_ready,
                "data_cleaned": self._data_cleaned,
                "recommender_ready": self._recommender_ready,
            }


class SystemEventsConsumer:
    def __init__(self, system_state: SystemState, reconnect_delay: float = 3.0) -> None:
        self._system_state = system_state
        self._reconnect_delay = reconnect_delay
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="gateway-system-events-consumer",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            connection: pika.BlockingConnection | None = None
            try:
                params = pika.URLParameters(RABBITMQ_URL)
                params.socket_timeout = 5
                connection = pika.BlockingConnection(params)
                channel = connection.channel()

                channel.exchange_declare(
                    exchange=SYSTEM_EVENTS_EXCHANGE,
                    exchange_type="topic",
                    durable=True,
                )
                channel.queue_declare(queue=GATEWAY_EVENTS_QUEUE, durable=True)
                channel.queue_bind(
                    exchange=SYSTEM_EVENTS_EXCHANGE,
                    queue=GATEWAY_EVENTS_QUEUE,
                    routing_key=ROUTING_KEY_DATA_CLEANED,
                )
                channel.queue_bind(
                    exchange=SYSTEM_EVENTS_EXCHANGE,
                    queue=GATEWAY_EVENTS_QUEUE,
                    routing_key=ROUTING_KEY_RECOMMENDER_READY,
                )

                logger.info("Connected to RabbitMQ and consuming %s", GATEWAY_EVENTS_QUEUE)

                for method, _properties, _body in channel.consume(
                    queue=GATEWAY_EVENTS_QUEUE,
                    inactivity_timeout=1.0,
                ):
                    if self._stop_event.is_set():
                        break
                    if method is None:
                        continue

                    routing_key = method.routing_key
                    if routing_key == ROUTING_KEY_DATA_CLEANED:
                        self._system_state.mark_data_cleaned()
                        logger.info("Received %s event", routing_key)
                    elif routing_key == ROUTING_KEY_RECOMMENDER_READY:
                        self._system_state.mark_recommender_ready()
                        logger.info("Received %s event", routing_key)

                    channel.basic_ack(delivery_tag=method.delivery_tag)

                channel.cancel()
            except Exception as exc:
                if not self._stop_event.is_set():
                    logger.warning(
                        "RabbitMQ consumer error (%s). Reconnecting in %.1fs...",
                        exc,
                        self._reconnect_delay,
                    )
                    self._stop_event.wait(self._reconnect_delay)
            finally:
                if connection is not None and connection.is_open:
                    try:
                        connection.close()
                    except Exception:
                        pass


def publish_review(payload: dict[str, Any]) -> None:
    connection: pika.BlockingConnection | None = None
    try:
        params = pika.URLParameters(RABBITMQ_URL)
        params.socket_timeout = 5
        connection = pika.BlockingConnection(params)
        channel = connection.channel()
        channel.queue_declare(queue=USER_REVIEWS_QUEUE, durable=True)
        channel.basic_publish(
            exchange="",
            routing_key=USER_REVIEWS_QUEUE,
            body=json.dumps(payload).encode("utf-8"),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
            ),
        )
    finally:
        if connection is not None and connection.is_open:
            try:
                connection.close()
            except Exception:
                pass
