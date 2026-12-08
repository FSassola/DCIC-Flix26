from datetime import datetime, timezone
import json
import logging
import time
from typing import Any

import pika

logger = logging.getLogger(__name__)

SYSTEM_EVENTS_EXCHANGE = "system.events"
DATA_CLEANED_ROUTING_KEY = "data.cleaned"


def publish_data_cleaned(
    rabbitmq_url: str,
    *,
    summary_metrics: dict[str, int] | None = None,
    max_attempts: int = 5,
    retry_delay_seconds: float = 2.0,
) -> None:
    """Publish durable data.cleaned event on RabbitMQ system.events topic exchange."""
    payload: dict[str, Any] = {
        "event": DATA_CLEANED_ROUTING_KEY,
        "state": "INDEXING",
        "cleaned": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if summary_metrics is not None:
        payload["metrics"] = summary_metrics

    body = json.dumps(payload)
    last_exc: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        connection = None
        try:
            params = pika.URLParameters(rabbitmq_url)
            connection = pika.BlockingConnection(params)
            channel = connection.channel()
            channel.exchange_declare(
                exchange=SYSTEM_EVENTS_EXCHANGE,
                exchange_type="topic",
                durable=True,
            )
            channel.basic_publish(
                exchange=SYSTEM_EVENTS_EXCHANGE,
                routing_key=DATA_CLEANED_ROUTING_KEY,
                body=body,
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=2,
                ),
            )
            logger.info("Published %s event to %s", DATA_CLEANED_ROUTING_KEY, SYSTEM_EVENTS_EXCHANGE)
            return
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "RabbitMQ publish attempt %d/%d failed: %s",
                attempt,
                max_attempts,
                exc,
            )
            if attempt < max_attempts:
                time.sleep(retry_delay_seconds)
        finally:
            if connection is not None and connection.is_open:
                try:
                    connection.close()
                except Exception:
                    pass

    raise RuntimeError(f"Failed to publish {DATA_CLEANED_ROUTING_KEY} to RabbitMQ") from last_exc
