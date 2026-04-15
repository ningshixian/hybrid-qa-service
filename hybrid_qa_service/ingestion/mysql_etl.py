from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text

from hybrid_qa_service.core.config import Settings
from hybrid_qa_service.db.session import get_mysql_engine
from hybrid_qa_service.ingestion.events import EventOperation, KnowledgeEvent


@dataclass
class SourceRow:
    id: str
    payload: dict
    source_type: str
    updated_at: datetime
    is_deleted: bool


class MySQLKnowledgeETL:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine = get_mysql_engine()

    def fetch_full_batches(self) -> Iterator[list[SourceRow]]:
        sql = text(
            f"""
            SELECT id, payload, source_type, updated_at, is_deleted
            FROM {self.settings.mysql.source_table}
            ORDER BY updated_at ASC, id ASC
            """
        )
        batch: list[SourceRow] = []
        with self.engine.connect() as connection:
            for row in connection.execute(sql):
                batch.append(self._to_source_row(row._mapping))
                if len(batch) >= self.settings.mysql.batch_size:
                    yield batch
                    batch = []
        if batch:
            yield batch

    def fetch_incremental(self, last_updated_at: datetime, last_pk: str = "") -> list[SourceRow]:
        sql = text(
            f"""
            SELECT id, payload, source_type, updated_at, is_deleted
            FROM {self.settings.mysql.source_table}
            WHERE updated_at > :updated_at
               OR (updated_at = :updated_at AND id > :last_pk)
            ORDER BY updated_at ASC, id ASC
            LIMIT :limit
            """
        )
        with self.engine.connect() as connection:
            rows = connection.execute(
                sql,
                {
                    "updated_at": last_updated_at,
                    "last_pk": last_pk,
                    "limit": self.settings.mysql.batch_size,
                },
            )
            return [self._to_source_row(row._mapping) for row in rows]

    def rows_to_events(self, rows: list[SourceRow]) -> list[KnowledgeEvent]:
        events: list[KnowledgeEvent] = []
        for row in rows:
            operation = EventOperation.DELETE if row.is_deleted else EventOperation.UPSERT
            events.append(
                KnowledgeEvent(
                    doc_id=row.id,
                    operation=operation,
                    payload=row.payload,
                    source=f"mysql_{row.source_type}",
                    source_id=row.id,
                    occurred_at=row.updated_at,
                )
            )
        return events

    @staticmethod
    def _to_source_row(payload) -> SourceRow:
        raw_payload = payload["payload"]
        if isinstance(raw_payload, str):
            raw_payload = json.loads(raw_payload)
        return SourceRow(
            id=payload["id"],
            payload=raw_payload,
            source_type=payload["source_type"],
            updated_at=payload["updated_at"],
            is_deleted=bool(payload["is_deleted"]),
        )
