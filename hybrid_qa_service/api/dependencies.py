from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from hybrid_qa_service.core.config import Settings, get_settings
from hybrid_qa_service.core.logging import configure_logging
from hybrid_qa_service.db.base import Base
from hybrid_qa_service.db.session import get_postgres_engine
from hybrid_qa_service.ingestion.kafka_bus import InMemoryEventBus, create_event_bus
from hybrid_qa_service.ingestion.normalizer import KnowledgeNormalizer
from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter
from hybrid_qa_service.retrieval.cache import QueryCache
from hybrid_qa_service.retrieval.service import HybridIndexRegistry, RetrievalService


class ServiceContainer:
    """应用级服务容器。

    这里集中初始化配置、数据库、转换器、缓存和索引注册表，
    让 API 与 Worker 复用同一套启动逻辑，避免各处重复拼装依赖。
    """

    def __init__(self, settings: Settings):
        configure_logging()
        self.settings = settings
        self._ensure_directories()
        Base.metadata.create_all(bind=get_postgres_engine())
        self.converter = QAJsonConverter()
        self.normalizer = KnowledgeNormalizer(self.converter)
        self.cache = QueryCache(settings.redis.url, settings.redis.ttl_seconds)
        self.registry = HybridIndexRegistry(settings)
        self.retrieval_service = RetrievalService(settings, self.registry, self.cache)
        self.event_bus = self._build_bus()
        if self.registry.status()["document_count"] == 0:
            self.bootstrap_from_demo()

    def bootstrap_from_demo(self) -> None:
        """首次启动时，从 demo 数据构建一个可查询的初始索引。"""
        data_path = self.settings.resolve_path(self.settings.app.data_path)
        payload = json.loads(data_path.read_text(encoding="utf-8"))
        documents = self.converter.convert_many(payload)
        self.registry.rebuild(documents)

    def _ensure_directories(self) -> None:
        """准备索引快照、模型和运行期产物目录。"""
        self.settings.resolve_path(self.settings.app.artifacts_dir).mkdir(parents=True, exist_ok=True)
        self.settings.resolve_path("artifacts/indexes").mkdir(parents=True, exist_ok=True)
        self.settings.resolve_path("artifacts/models").mkdir(parents=True, exist_ok=True)

    def _build_bus(self):
        """根据配置选择 Kafka 事件总线或进程内内存总线。"""
        if self.settings.pathway.enabled:
            return create_event_bus(self.settings.kafka.bootstrap_servers)
        return InMemoryEventBus()


@lru_cache(maxsize=1)
def get_container() -> ServiceContainer:
    """返回全局单例容器。"""
    return ServiceContainer(get_settings())


def get_retrieval_service() -> RetrievalService:
    """供 FastAPI 依赖注入检索服务。"""
    return get_container().retrieval_service


def get_converter() -> QAJsonConverter:
    """供接口直接复用 QA -> Document 转换器。"""
    return get_container().converter
