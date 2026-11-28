from __future__ import annotations

import logging
import time

from hybrid_qa_service.core.config import Settings, get_settings
from hybrid_qa_service.core.interfaces import EventBus
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.core.models import Document
from hybrid_qa_service.db.repositories import BusinessRuleRepository, RetrievalDocumentRepository
from hybrid_qa_service.db.session import create_postgres_engine, create_session_factory
from hybrid_qa_service.ingestion.events import EventOperation
from hybrid_qa_service.ingestion.kafka_bus import build_event_bus
from hybrid_qa_service.ingestion.normalizer import KnowledgeNormalizer
from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter

logger = logging.getLogger(__name__)


class PathwayWorker:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        event_bus: EventBus | None = None,
        normalizer: KnowledgeNormalizer | None = None,
        rules: BusinessRuleRepository | None = None,
        documents: RetrievalDocumentRepository | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.event_bus = event_bus or build_event_bus(self.settings)
        self.normalizer = normalizer or KnowledgeNormalizer(QAJsonConverter(self.settings.rules))
        if rules is not None and documents is not None:
            self.rules = rules
            self.documents = documents
        else:
            session_factory = create_session_factory(create_postgres_engine(self.settings))
            self.rules = rules or BusinessRuleRepository(session_factory)
            self.documents = documents or RetrievalDocumentRepository(session_factory)

    def process_once(self, limit: int | None = None) -> int:
        consumed_raw = 0
        emitted = 0
        rules = self.rules.list_active()
        consumer = self.event_bus.consume(self.settings.kafka.raw_topic, self.settings.kafka.group_id)
        for event in consumer:
            normalized_events = self.normalizer.normalize_event(event, rules)
            for normalized in normalized_events:
                if normalized.operation == EventOperation.DELETE:
                    self.documents.delete_by_source(normalized.source_id)
                elif normalized.operation == EventOperation.UPSERT:
                    self.documents.upsert_many([Document.from_dict(normalized.payload)])
                self.event_bus.publish(self.settings.kafka.normalized_topic, normalized)
                emitted += 1
            consumed_raw += 1
            if limit is not None and consumed_raw >= limit:
                break
        return emitted

    def run_forever(self) -> None:
        while True:
            self.process_once()
            time.sleep(1)


def main() -> None:
    configure_logging()
    worker = PathwayWorker()
    worker.run_forever()


if __name__ == "__main__":
    main()
