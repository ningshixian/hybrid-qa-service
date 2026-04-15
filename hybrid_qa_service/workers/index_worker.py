from __future__ import annotations

import logging
import time

from hybrid_qa_service.api.dependencies import get_container
from hybrid_qa_service.core.config import get_settings
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.core.models import Document
from hybrid_qa_service.db.repositories import RetrievalDocumentRepository
from hybrid_qa_service.ingestion.events import EventOperation
from hybrid_qa_service.ingestion.kafka_bus import create_event_bus

logger = logging.getLogger(__name__)


class IndexWorker:
    def __init__(self):
        self.settings = get_settings()
        self.container = get_container()
        self.repository = RetrievalDocumentRepository()
        self.event_bus = create_event_bus(self.settings.kafka.bootstrap_servers, prefer_in_memory=False)

    def process_once(self, limit: int | None = None) -> int:
        processed = 0
        consumer = self.event_bus.consume(self.settings.kafka.normalized_topic, self.settings.kafka.group_id + "-index")
        for event in consumer:
            if event.operation == EventOperation.DELETE:
                self.container.registry.delete_by_source(event.source_id)
            elif event.operation == EventOperation.REBUILD:
                self.container.registry.rebuild(self.repository.list_documents())
            else:
                self.container.registry.upsert([Document.from_dict(event.payload)])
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
    worker = IndexWorker()
    worker.run_forever()


if __name__ == "__main__":
    main()
