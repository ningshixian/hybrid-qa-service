from __future__ import annotations

import logging
import time

from apscheduler.schedulers.blocking import BlockingScheduler

from hybrid_qa_service.core.config import get_settings
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.db.repositories import CheckpointRepository
from hybrid_qa_service.ingestion.kafka_bus import create_event_bus
from hybrid_qa_service.ingestion.mysql_etl import MySQLKnowledgeETL

logger = logging.getLogger(__name__)


class ETLWorker:
    def __init__(self):
        self.settings = get_settings()
        self.etl = MySQLKnowledgeETL(self.settings)
        self.event_bus = create_event_bus(self.settings.kafka.bootstrap_servers, prefer_in_memory=False)
        self.checkpoints = CheckpointRepository()

    def full_sync(self) -> int:
        total = 0
        for batch in self.etl.fetch_full_batches():
            for event in self.etl.rows_to_events(batch):
                self.event_bus.publish(self.settings.kafka.raw_topic, event)
                total += 1
        logger.info("Full sync published %s events", total)
        return total

    def incremental_sync(self) -> int:
        last_updated_at, last_pk = self.checkpoints.get(self.settings.etl.checkpoint_key)
        rows = self.etl.fetch_incremental(last_updated_at, last_pk)
        if not rows:
            return 0
        events = self.etl.rows_to_events(rows)
        for event in events:
            self.event_bus.publish(self.settings.kafka.raw_topic, event)
        last_row = rows[-1]
        self.checkpoints.save(self.settings.etl.checkpoint_key, last_row.updated_at, last_row.id)
        logger.info("Incremental sync published %s events", len(events))
        return len(events)

    def run_forever(self) -> None:
        scheduler = BlockingScheduler()
        scheduler.add_job(self.full_sync, "cron", hour="*/6")
        scheduler.add_job(self.incremental_sync, "interval", seconds=self.settings.etl.incremental_poll_seconds)
        scheduler.start()


def main() -> None:
    configure_logging()
    worker = ETLWorker()
    try:
        worker.run_forever()
    except Exception:
        logger.exception("ETL worker failed")
        time.sleep(1)
        raise


if __name__ == "__main__":
    main()
