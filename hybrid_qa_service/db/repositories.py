from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from hybrid_qa_service.core.models import BusinessRule, Document
from hybrid_qa_service.db.models import (
    BusinessRuleORM,
    DocumentAnswerORM,
    QueryAuditLogORM,
    RetrievalDocumentORM,
    SyncCheckpointORM,
)
from hybrid_qa_service.db.session import session_scope


class RetrievalDocumentRepository:
    def upsert_many(self, documents: list[Document]) -> None:
        with session_scope() as session:
            for document in documents:
                record = session.get(RetrievalDocumentORM, document.id)
                if record is None:
                    record = RetrievalDocumentORM(
                        id=document.id,
                        source_id=document.source_id or document.id,
                        source=document.source,
                        topic=document.topic,
                        content=document.content,
                        answer=document.answer,
                        metadata_json=document.metadata,
                        updated_at=document.updated_at,
                        is_active=document.is_active,
                    )
                    session.add(record)
                else:
                    record.source_id = document.source_id or document.id
                    record.source = document.source
                    record.topic = document.topic
                    record.content = document.content
                    record.answer = document.answer
                    record.metadata_json = document.metadata
                    record.updated_at = document.updated_at
                    record.is_active = document.is_active
                answer_rows = session.scalars(
                    select(DocumentAnswerORM).where(DocumentAnswerORM.document_id == document.id)
                ).all()
                for answer_row in answer_rows:
                    session.delete(answer_row)
                session.add(
                    DocumentAnswerORM(
                        document_id=document.id,
                        answer_text=document.answer,
                        metadata_json=document.metadata,
                    )
                )
            session.commit()

    def delete_by_source(self, source_id: str) -> None:
        with session_scope() as session:
            records = session.scalars(
                select(RetrievalDocumentORM).where(RetrievalDocumentORM.source_id == source_id)
            ).all()
            for record in records:
                session.delete(record)
            session.commit()

    def list_documents(self) -> list[Document]:
        with session_scope() as session:
            records = session.scalars(select(RetrievalDocumentORM)).all()
            return [
                Document(
                    id=record.id,
                    content=record.content,
                    answer=record.answer,
                    topic=record.topic,
                    metadata=record.metadata_json,
                    source=record.source,
                    source_id=record.source_id,
                    updated_at=record.updated_at,
                    is_active=record.is_active,
                )
                for record in records
            ]


class BusinessRuleRepository:
    def list_active(self) -> list[BusinessRule]:
        with session_scope() as session:
            rules = session.scalars(select(BusinessRuleORM).where(BusinessRuleORM.is_active == True)).all()
            return [
                BusinessRule(
                    id=str(rule.id),
                    name=rule.name,
                    rule_type=rule.rule_type,
                    config=rule.config_json,
                    priority=rule.priority,
                    is_active=rule.is_active,
                )
                for rule in rules
            ]


class CheckpointRepository:
    def get(self, checkpoint_key: str) -> tuple[datetime, str]:
        with session_scope() as session:
            checkpoint = session.scalar(
                select(SyncCheckpointORM).where(SyncCheckpointORM.checkpoint_key == checkpoint_key)
            )
            if checkpoint is None:
                return datetime(1970, 1, 1, tzinfo=timezone.utc), ""
            updated_at, last_pk = checkpoint.checkpoint_value.split("|", 1)
            return datetime.fromisoformat(updated_at), last_pk

    def save(self, checkpoint_key: str, updated_at: datetime, last_pk: str) -> None:
        value = f"{updated_at.isoformat()}|{last_pk}"
        with session_scope() as session:
            checkpoint = session.scalar(
                select(SyncCheckpointORM).where(SyncCheckpointORM.checkpoint_key == checkpoint_key)
            )
            if checkpoint is None:
                checkpoint = SyncCheckpointORM(
                    checkpoint_key=checkpoint_key,
                    checkpoint_value=value,
                    updated_at=datetime.now(timezone.utc),
                )
                session.add(checkpoint)
            else:
                checkpoint.checkpoint_value = value
                checkpoint.updated_at = datetime.now(timezone.utc)
            session.commit()


class QueryAuditRepository:
    def add(
        self,
        *,
        query: str,
        mode: str,
        top_k: int,
        filters: dict | None,
        response: dict,
        cache_hit: bool,
        latency_ms: float,
    ) -> None:
        with session_scope() as session:
            session.add(
                QueryAuditLogORM(
                    query=query,
                    mode=mode,
                    top_k=top_k,
                    filters_json=filters,
                    response_json=response,
                    cache_hit=cache_hit,
                    latency_ms=latency_ms,
                    created_at=datetime.now(timezone.utc),
                )
            )
            session.commit()
