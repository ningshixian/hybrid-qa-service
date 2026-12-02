from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Engine, bindparam, create_engine, text

from hybrid_qa_service.core.config import Settings
from hybrid_qa_service.core.models import ensure_utc, utc_now
from hybrid_qa_service.ingestion.events import EventOperation, KnowledgeEvent

_VALID_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class SourceRow:
    id: str
    payload: dict[str, Any]
    source_type: str
    updated_at: datetime
    is_deleted: bool


class MySQLKnowledgeETL:
    """Reads full and incremental source knowledge batches from MySQL."""

    def __init__(self, settings: Settings, engine: Engine | None = None) -> None:
        self.settings = settings
        self.source_table = self._validate_table_name(settings.mysql.source_table)
        self.engine = engine or create_engine(settings.mysql.url, future=True)

    @staticmethod
    def _validate_table_name(table_name: str) -> str:
        if not _VALID_TABLE_NAME.fullmatch(table_name):
            raise ValueError(f"Invalid MySQL source table identifier: {table_name!r}")
        return table_name

    def fetch_full_batches(self) -> Iterator[list[SourceRow]]:
        sql = text(
            f"""
            SELECT id, payload, source_type, updated_at, is_deleted
            FROM {self.source_table}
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
            FROM {self.source_table}
            WHERE updated_at > :updated_at
               OR (updated_at = :updated_at AND id > :last_pk)
            ORDER BY updated_at ASC, id ASC
            LIMIT :limit
            """
        ).bindparams(bindparam("updated_at", type_=DateTime(timezone=True)))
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
    def _to_source_row(payload: Any) -> SourceRow:
        raw_payload = payload["payload"]
        if isinstance(raw_payload, str):
            raw_payload = json.loads(raw_payload)
        updated_at = ensure_utc(payload["updated_at"]) or utc_now()
        return SourceRow(
            id=str(payload["id"]),
            payload=raw_payload,
            source_type=str(payload["source_type"]),
            updated_at=updated_at,
            is_deleted=bool(payload["is_deleted"]),
        )
