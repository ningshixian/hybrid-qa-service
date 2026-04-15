from __future__ import annotations

import logging
import time

from hybrid_qa_service.core.config import get_settings
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.db.repositories import BusinessRuleRepository, RetrievalDocumentRepository
from hybrid_qa_service.ingestion.events import EventOperation
from hybrid_qa_service.ingestion.kafka_bus import create_event_bus
from hybrid_qa_service.ingestion.normalizer import KnowledgeNormalizer

logger = logging.getLogger(__name__)


class PathwayWorker:
    def __init__(self):
        self.settings = get_settings()
        self.event_bus = create_event_bus(self.settings.kafka.bootstrap_servers, prefer_in_memory=False)
        self.normalizer = KnowledgeNormalizer()
        self.rules = BusinessRuleRepository()
        self.documents = RetrievalDocumentRepository()

    def process_once(self, limit: int | None = None) -> int:
        processed = 0
        rules = self.rules.list_active()
        consumer = self.event_bus.consume(self.settings.kafka.raw_topic, self.settings.kafka.group_id)
        for event in consumer:
            normalized_events = self.normalizer.normalize_event(event, rules)
            for normalized in normalized_events:
                if normalized.operation == EventOperation.DELETE:
                    self.documents.delete_by_source(normalized.source_id)
                else:
                    document = self.normalizer.converter.convert_one(normalized.payload) if "standard_question" in normalized.payload else []
                    if document:
                        self.documents.upsert_many(document)
                    elif {"content", "answer", "topic"}.issubset(normalized.payload):
                        from hybrid_qa_service.core.models import Document

                        self.documents.upsert_many([Document.from_dict(normalized.payload)])
                self.event_bus.publish(self.settings.kafka.normalized_topic, normalized)
                processed += 1
            if limit is not None and processed >= limit:
                break
        return processed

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
