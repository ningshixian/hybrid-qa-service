from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select

from hybrid_qa_service.core.models import Document
from hybrid_qa_service.db.base import Base
from hybrid_qa_service.db.models import BusinessRuleORM, DocumentAnswerORM, QueryAuditLogORM
from hybrid_qa_service.db.repositories import (
    BusinessRuleRepository,
    CheckpointRepository,
    QueryAuditRepository,
    RetrievalDocumentRepository,
)
from hybrid_qa_service.db.session import create_session_factory, session_scope


def _make_session_factory(tmp_path: Path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'repo_test.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    return create_session_factory(engine)


def test_document_repository_upsert_list_and_cascade_delete(tmp_path: Path) -> None:
    factory = _make_session_factory(tmp_path)
    repo = RetrievalDocumentRepository(factory)

    doc = Document(
        id="doc-1",
        content="如何绑定车辆？",
        answer="扫描二维码。",
        topic="vehicle",
        source="mysql_faq",
        source_id="src-1",
        metadata={"tenant": "demo"},
    )
    repo.upsert_many([doc])
    listed = repo.list_documents()
    assert len(listed) == 1
    assert listed[0].updated_at.tzinfo is not None

    repo.delete_by_source("src-1")
    assert repo.list_documents() == []
    with session_scope(factory) as session:
        answers = session.scalars(select(DocumentAnswerORM)).all()
        assert answers == []


def test_session_scope_rolls_back_on_error(tmp_path: Path) -> None:
    factory = _make_session_factory(tmp_path)
    with pytest.raises(RuntimeError):
        with session_scope(factory) as session:
            session.add(
                BusinessRuleORM(
                    name="r1",
                    rule_type="priority_boost",
                    priority=10,
                    is_active=True,
                    config_json={},
                )
            )
            raise RuntimeError("boom")

    rules_repo = BusinessRuleRepository(factory)
    assert rules_repo.list_active() == []


def test_checkpoint_and_audit_repositories(tmp_path: Path) -> None:
    factory = _make_session_factory(tmp_path)
    checkpoints = CheckpointRepository(factory)
    default_ts, default_pk = checkpoints.get("missing")
    assert default_ts.year == 1970
    assert default_pk == ""

    ts = datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc)
    checkpoints.save("mysql_source", ts, "pk-99")
    loaded_ts, loaded_pk = checkpoints.get("mysql_source")
    assert loaded_ts == ts
    assert loaded_pk == "pk-99"

    audits = QueryAuditRepository(factory)
    audits.add(
        query="reset password",
        mode="hybrid",
        top_k=3,
        filters={"tenant": "demo"},
        response={"results": []},
        cache_hit=False,
        latency_ms=1.5,
    )
    with session_scope(factory) as session:
        logs = session.scalars(select(QueryAuditLogORM)).all()
        assert len(logs) == 1
        assert logs[0].created_at is not None
