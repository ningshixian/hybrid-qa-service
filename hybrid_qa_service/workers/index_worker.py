from __future__ import annotations

import logging
import time

from hybrid_qa_service.core.interfaces import EventBus
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.core.models import Document
from hybrid_qa_service.db.repositories import RetrievalDocumentRepository
from hybrid_qa_service.ingestion.events import EventOperation
from hybrid_qa_service.runtime import ServiceContainer, get_container

logger = logging.getLogger(__name__)


class IndexWorker:
    def __init__(
        self,
        *,
        container: ServiceContainer | None = None,
        repository: RetrievalDocumentRepository | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.container = container or get_container()
        self.settings = self.container.settings
        self.repository = repository or RetrievalDocumentRepository(self.container.session_factory)
        self.event_bus = event_bus or self.container.event_bus

    def process_once(self, limit: int | None = None) -> int:
        processed = 0
        consumer = self.event_bus.consume(
            self.settings.kafka.normalized_topic,
            f"{self.settings.kafka.group_id}-index",
        )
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
