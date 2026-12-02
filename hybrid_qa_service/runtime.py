from __future__ import annotations

import json
import logging
from functools import lru_cache

from hybrid_qa_service.core.config import Settings, get_settings
from hybrid_qa_service.core.interfaces import EventBus
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.core.models import QueryAuditEntry
from hybrid_qa_service.db.base import Base
from hybrid_qa_service.db.repositories import QueryAuditRepository
from hybrid_qa_service.db.session import create_postgres_engine, create_session_factory
from hybrid_qa_service.ingestion.kafka_bus import build_event_bus
from hybrid_qa_service.ingestion.normalizer import KnowledgeNormalizer
from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter
from hybrid_qa_service.retrieval.cache import QueryCache
from hybrid_qa_service.retrieval.service import HybridIndexRegistry, RetrievalService

logger = logging.getLogger(__name__)


class ServiceContainer:
    """Application composition root shared across API and background workers."""

    def __init__(self, settings: Settings, *, bootstrap_demo: bool = True) -> None:
        configure_logging()
        self.settings = settings
        self._ensure_directories()

        self.engine = create_postgres_engine(settings)
        self.session_factory = create_session_factory(self.engine)
        Base.metadata.create_all(bind=self.engine)

        self.converter = QAJsonConverter(settings.rules)
        self.normalizer = KnowledgeNormalizer(self.converter)
        self.cache = QueryCache(settings.redis.url, settings.redis.ttl_seconds)
        self.registry = HybridIndexRegistry(settings)
        self.audit_repository = QueryAuditRepository(self.session_factory)
        self.retrieval_service = RetrievalService(
            settings,
            self.registry,
            self.cache,
            audit_hook=self._record_audit,
        )
        self.event_bus: EventBus = build_event_bus(settings)
        if bootstrap_demo and self.registry.status()["document_count"] == 0:
            self.bootstrap_from_demo()

    def bootstrap_from_demo(self) -> None:
        """Build an initial searchable index from demo data on cold start."""
        data_path = self.settings.resolve_path(self.settings.app.data_path)
        payload = json.loads(data_path.read_text(encoding="utf-8"))
        documents = self.converter.convert_many(payload)
        self.registry.rebuild(documents)

    def _record_audit(self, entry: QueryAuditEntry) -> None:
        try:
            self.audit_repository.add(
                query=entry.query,
                mode=entry.mode.value,
                top_k=entry.top_k,
                filters=entry.filters,
                response=entry.response_payload,
                cache_hit=entry.cache_hit,
                latency_ms=entry.latency_ms,
            )
        except Exception as exc:
            logger.warning("Failed to record query audit entry: %s", exc)

    def _ensure_directories(self) -> None:
        self.settings.resolve_path(self.settings.app.artifacts_dir).mkdir(parents=True, exist_ok=True)
        self.settings.resolve_path(self.settings.app.index_manifest_path).parent.mkdir(parents=True, exist_ok=True)
        self.settings.resolve_path(self.settings.training.whitening_path).parent.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        """Release external connections and database engine pools on shutdown."""
        self.cache.close()
        self.engine.dispose()


@lru_cache(maxsize=1)
def get_container() -> ServiceContainer:
    """Return the process-wide default ServiceContainer."""
    return ServiceContainer(get_settings())


def reset_container_cache() -> None:
    get_container.cache_clear()
