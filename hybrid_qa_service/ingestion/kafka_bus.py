from __future__ import annotations

import logging
from collections import defaultdict, deque
from typing import Any, Iterator

from hybrid_qa_service.core.config import Settings
from hybrid_qa_service.core.interfaces import EventBus
from hybrid_qa_service.ingestion.events import KnowledgeEvent

logger = logging.getLogger(__name__)


class InMemoryEventBus:
    """In-memory topic queue implementing the EventBus contract for local dev and tests."""

    def __init__(self) -> None:
        self._topics: dict[str, deque[KnowledgeEvent]] = defaultdict(deque)

    def publish(self, topic: str, event: KnowledgeEvent) -> None:
        self._topics[topic].append(event)

    def consume(self, topic: str, group_id: str | None = None) -> Iterator[KnowledgeEvent]:
        _ = group_id  # Single-process in-memory queue does not track consumer group offsets.
        while self._topics[topic]:
            yield self._topics[topic].popleft()


class KafkaEventBus:
    """Kafka-backed EventBus using lazy client initialization."""

    def __init__(self, bootstrap_servers: list[str]) -> None:
        self.bootstrap_servers = bootstrap_servers
        self._producer: Any = None
        self._consumer_cls: Any = None

    def _ensure_clients(self) -> tuple[Any, Any]:
        if self._producer is not None and self._consumer_cls is not None:
            return self._producer, self._consumer_cls
        try:
            from kafka import KafkaConsumer, KafkaProducer
        except Exception as exc:
            raise RuntimeError("kafka-python is required for KafkaEventBus") from exc
        self._producer = KafkaProducer(
            bootstrap_servers=self.bootstrap_servers,
            value_serializer=lambda value: value.to_json().encode("utf-8"),
        )
        self._consumer_cls = KafkaConsumer
        return self._producer, self._consumer_cls

    def publish(self, topic: str, event: KnowledgeEvent) -> None:
        producer, _ = self._ensure_clients()
        producer.send(topic, event)
        producer.flush()

    def consume(self, topic: str, group_id: str | None = None) -> Iterator[KnowledgeEvent]:
        _, consumer_cls = self._ensure_clients()
        consumer = consumer_cls(
            topic,
            bootstrap_servers=self.bootstrap_servers,
            group_id=group_id,
            value_deserializer=lambda value: KnowledgeEvent.from_json(value.decode("utf-8")),
            auto_offset_reset="earliest",
            enable_auto_commit=True,
        )
        for message in consumer:
            yield message.value


def create_event_bus(
    bootstrap_servers: list[str],
    prefer_in_memory: bool = False,
    backend: str = "auto",
) -> EventBus:
    """Create the configured EventBus implementation."""
    if prefer_in_memory or backend == "memory":
        return InMemoryEventBus()
    if backend == "kafka":
        return KafkaEventBus(bootstrap_servers)
    try:
        return KafkaEventBus(bootstrap_servers)
    except Exception as exc:
        logger.warning("Falling back to in-memory event bus: %s", exc)
        return InMemoryEventBus()


def build_event_bus(settings: Settings) -> EventBus:
    """Single source of truth for constructing the EventBus from Settings."""
    return create_event_bus(
        bootstrap_servers=settings.kafka.bootstrap_servers,
        backend=settings.kafka.backend,
    )
