from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from hybrid_qa_service.core.config import load_settings
from hybrid_qa_service.core.models import Document
from hybrid_qa_service.db.base import Base
from hybrid_qa_service.db.models import BusinessRuleORM
from hybrid_qa_service.db.repositories import (
    BusinessRuleRepository,
    CheckpointRepository,
    RetrievalDocumentRepository,
)
from hybrid_qa_service.db.session import session_scope
from hybrid_qa_service.ingestion.events import EventOperation, KnowledgeEvent
from hybrid_qa_service.ingestion.kafka_bus import InMemoryEventBus
from hybrid_qa_service.ingestion.mysql_etl import MySQLKnowledgeETL
from hybrid_qa_service.runtime import ServiceContainer
from hybrid_qa_service.workers.etl_worker import ETLWorker
from hybrid_qa_service.workers.index_worker import IndexWorker
from hybrid_qa_service.workers.pathway_worker import PathwayWorker


def test_etl_pathway_and_index_workers_end_to_end(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HYBRID_QA_APP__ARTIFACTS_DIR", str(tmp_path))
    monkeypatch.setenv("HYBRID_QA_APP__INDEX_MANIFEST_PATH", str(tmp_path / "indexes" / "manifest.json"))
    monkeypatch.setenv("HYBRID_QA_TRAINING__WHITENING_PATH", str(tmp_path / "models" / "whitening.pkl"))
    monkeypatch.setenv("HYBRID_QA_POSTGRES__URL", f"sqlite+pysqlite:///{tmp_path / 'pg.db'}")
    monkeypatch.setenv("HYBRID_QA_KAFKA__BACKEND", "memory")

    settings = load_settings()

    # Prepare an isolated SQLite database emulating MySQL source_knowledge
    mysql_engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'mysql.db'}", future=True)
    with mysql_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE source_knowledge (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    is_deleted INTEGER NOT NULL DEFAULT 0
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO source_knowledge (id, payload, source_type, updated_at, is_deleted)
                VALUES (
                    'faq-200',
                    '{"id":"faq-200","standard_question":"如何开启哨兵模式？","similar_questions":["哨兵模式怎么开？"],"answer":"在中控安全菜单开启。","category":"vehicle","source":"mysql_faq"}',
                    'faq',
                    '2026-04-15 10:00:00',
                    0
                )
                """
            )
        )

    container = ServiceContainer(settings, bootstrap_demo=False)
    Base.metadata.create_all(bind=container.engine)
    session_factory = container.session_factory
    with session_scope(session_factory) as session:
        session.add(
            BusinessRuleORM(
                name="faq_boost",
                rule_type="priority_boost",
                priority=10,
                is_active=True,
                config_json={"source": "mysql_faq", "boost": 50},
            )
        )

    bus = InMemoryEventBus()
    container.event_bus = bus
    etl = MySQLKnowledgeETL(settings, engine=mysql_engine)
    etl_worker = ETLWorker(
        settings=settings,
        etl=etl,
        event_bus=bus,
        checkpoints=CheckpointRepository(session_factory),
    )
    published = etl_worker.incremental_sync()
    assert published == 1

    pathway_worker = PathwayWorker(
        settings=settings,
        event_bus=bus,
        rules=BusinessRuleRepository(session_factory),
        documents=RetrievalDocumentRepository(session_factory),
    )
    emitted = pathway_worker.process_once(limit=1)
    assert emitted == 2  # standard_question + 1 similar_question

    index_worker = IndexWorker(container=container, event_bus=bus)
    indexed = index_worker.process_once()
    assert indexed == 2
    assert container.registry.status()["document_count"] == 2
    assert all(doc.metadata["priority"] == 150 for doc in container.registry.all_documents())

    # Verify REBUILD operation via IndexWorker from DB repository
    bus.publish(
        settings.kafka.normalized_topic,
        KnowledgeEvent(
            doc_id="*",
            operation=EventOperation.REBUILD,
            payload={},
            source="system",
            source_id="*",
            occurred_at=datetime.now(timezone.utc),
        ),
    )
    assert index_worker.process_once(limit=1) == 1
    assert isinstance(container.registry.all_documents()[0], Document)
