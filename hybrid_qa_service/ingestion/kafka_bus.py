from __future__ import annotations

import logging
from collections import defaultdict, deque
from typing import Iterator

from hybrid_qa_service.ingestion.events import KnowledgeEvent

logger = logging.getLogger(__name__)


class InMemoryEventBus:
    def __init__(self) -> None:
        self._topics: dict[str, deque[KnowledgeEvent]] = defaultdict(deque)

    def publish(self, topic: str, event: KnowledgeEvent) -> None:
        self._topics[topic].append(event)

    def consume(self, topic: str) -> Iterator[KnowledgeEvent]:
        while self._topics[topic]:
            yield self._topics[topic].popleft()


class KafkaEventBus:
    def __init__(self, bootstrap_servers: list[str]):
        self.bootstrap_servers = bootstrap_servers
        self._producer = None
        self._consumer_cls = None

    def _ensure_client(self) -> None:
        if self._producer is not None:
            return
        try:
            from kafka import KafkaConsumer, KafkaProducer
        except Exception as exc:
            raise RuntimeError("kafka-python is required for KafkaEventBus") from exc
        self._producer = KafkaProducer(
            bootstrap_servers=self.bootstrap_servers,
            value_serializer=lambda value: value.to_json().encode("utf-8"),
        )
        self._consumer_cls = KafkaConsumer

    def publish(self, topic: str, event: KnowledgeEvent) -> None:
        self._ensure_client()
        assert self._producer is not None
        self._producer.send(topic, event)
        self._producer.flush()

    def consume(self, topic: str, group_id: str) -> Iterator[KnowledgeEvent]:
        self._ensure_client()
        consumer = self._consumer_cls(
            topic,
            bootstrap_servers=self.bootstrap_servers,
            group_id=group_id,
            value_deserializer=lambda value: KnowledgeEvent.from_json(value.decode("utf-8")),
            auto_offset_reset="earliest",
            enable_auto_commit=True,
        )
        for message in consumer:
            yield message.value


def create_event_bus(bootstrap_servers: list[str], prefer_in_memory: bool = False):
    if prefer_in_memory:
        return InMemoryEventBus()
    try:
        return KafkaEventBus(bootstrap_servers)
    except Exception as exc:
        logger.warning("Falling back to in-memory event bus: %s", exc)
        return InMemoryEventBus()
