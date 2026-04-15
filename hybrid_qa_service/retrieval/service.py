from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from hybrid_qa_service.core.config import Settings
from hybrid_qa_service.core.models import Document, SearchHit, SearchMode
from hybrid_qa_service.retrieval.bm25_index import BM25MicroBatchIndexer
from hybrid_qa_service.retrieval.cache import QueryCache
from hybrid_qa_service.retrieval.dense_index import DenseFaissIndex
from hybrid_qa_service.retrieval.filters import pre_filter, priority_rule_filter, validity_filter
from hybrid_qa_service.retrieval.fusion import apply_rerank_scores, fuse_hits, similarity_payload
from hybrid_qa_service.retrieval.rerankers import CrossEncoderReranker, LLMRerankerAdapter
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore
from hybrid_qa_service.retrieval.vector_processor import VectorProcessor


def normalize_query(query: str) -> str:
    """统一查询文本格式，提升缓存命中率并减少检索波动。"""
    return " ".join(query.strip().lower().split())


class HybridIndexRegistry:
    """管理当前活跃索引及其版本快照。

    这个类负责：
    - 重建和增量更新 FAISS/BM25
    - 保存索引快照到 `artifacts/indexes/<version>/`
    - 通过 manifest 标记当前活跃版本
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = InMemoryDocumentStore()
        self.vector_processor = VectorProcessor(
            model_name=settings.training.encoder_model_name,
            whitening_dim=settings.training.whitening_dim,
            normalize_vectors=settings.training.normalize_vectors,
        )
        self.dense = DenseFaissIndex(self.vector_processor, self.store)
        self.sparse = BM25MicroBatchIndexer(
            self.store,
            rebuild_interval_seconds=settings.retrieval.bm25_rebuild_interval_seconds,
            rebuild_event_threshold=settings.retrieval.bm25_rebuild_event_threshold,
        )
        self.current_version = "bootstrap"
        self.manifest_path = settings.resolve_path(settings.app.index_manifest_path)
        self.load_latest()

    def rebuild(self, documents: list[Document]) -> str:
        """全量重建索引，并生成新的版本快照。"""
        self.store = InMemoryDocumentStore(documents)
        dense_vectors = self.vector_processor._encode([document.content for document in documents]) if documents else None
        if dense_vectors is not None and len(dense_vectors) > 0:
            self.vector_processor.fit_whitening(dense_vectors)
            whitening_path = self.settings.resolve_path(self.settings.training.whitening_path)
            whitening_path.parent.mkdir(parents=True, exist_ok=True)
            self.vector_processor.save_whitening(whitening_path)
        self.dense = DenseFaissIndex(self.vector_processor, self.store)
        self.sparse = BM25MicroBatchIndexer(
            self.store,
            rebuild_interval_seconds=self.settings.retrieval.bm25_rebuild_interval_seconds,
            rebuild_event_threshold=self.settings.retrieval.bm25_rebuild_event_threshold,
        )
        self.dense.rebuild(documents)
        self.sparse.rebuild(documents)
        self.current_version = self._snapshot()
        return self.current_version

    def upsert(self, documents: list[Document]) -> str:
        """增量写入或覆盖文档，同时更新稠密与稀疏索引。"""
        self.store.upsert_many(documents)
        self.dense.upsert(documents)
        self.sparse.queue_documents(documents)
        self.sparse.apply_pending()
        self.current_version = self._snapshot()
        return self.current_version

    def delete_by_source(self, source_id: str) -> str:
        """按 source_id 删除一组展开后的子文档。"""
        document_ids = [document.id for document in self.store.all() if document.source_id == source_id]
        self.store.delete_many(document_ids)
        self.dense.delete(document_ids)
        self.sparse.queue_deletes(document_ids)
        self.sparse.apply_pending()
        self.current_version = self._snapshot()
        return self.current_version

    def all_documents(self) -> list[Document]:
        return self.store.all()

    def status(self) -> dict[str, Any]:
        return {
            "index_version": self.current_version,
            "document_count": self.store.size(),
            "manifest_path": str(self.manifest_path),
        }

    def load_latest(self) -> None:
        """从 manifest 恢复最近一次持久化的索引版本。"""
        manifest = self.manifest_path
        if not manifest.exists():
            return
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        version_dir = Path(payload["version_dir"])
        docs_store = InMemoryDocumentStore.load(version_dir / "documents.json")
        if docs_store.size() == 0:
            return
        self.store = docs_store
        self.dense = DenseFaissIndex(self.vector_processor, self.store)
        self.sparse = BM25MicroBatchIndexer(
            self.store,
            rebuild_interval_seconds=self.settings.retrieval.bm25_rebuild_interval_seconds,
            rebuild_event_threshold=self.settings.retrieval.bm25_rebuild_event_threshold,
        )
        whitening_path = self.settings.resolve_path(self.settings.training.whitening_path)
        if whitening_path.exists():
            self.vector_processor.load_whitening(whitening_path)
        dense_path = version_dir / "dense.pkl"
        if dense_path.exists():
            self.dense.load(dense_path)
        else:
            self.dense.rebuild(self.store.all())
        self.sparse.rebuild(self.store.all())
        self.current_version = payload["version"]

    def _snapshot(self) -> str:
        """持久化当前内存索引，供 API/Worker 热切换加载。"""
        version = uuid4().hex
        version_dir = self.settings.resolve_path(f"artifacts/indexes/{version}")
        version_dir.mkdir(parents=True, exist_ok=True)
        self.store.save(version_dir / "documents.json")
        self.dense.persist(version_dir / "dense.pkl")
        self.sparse.persist(version_dir / "bm25.pkl")
        manifest = {
            "version": version,
            "version_dir": str(version_dir),
            "document_count": self.store.size(),
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return version


class RetrievalService:
    """统一检索服务。

    负责串联：
    1. 查询标准化
    2. 缓存命中判断
    3. 稠密 / BM25 / 混合召回
    4. Metadata 预过滤、有效性过滤、优先级规则增强
    5. CrossEncoder 重排与最终融合
    """

    def __init__(
        self,
        settings: Settings,
        registry: HybridIndexRegistry,
        cache: QueryCache,
    ):
        self.settings = settings
        self.registry = registry
        self.cache = cache
        self.cross_encoder = CrossEncoderReranker(settings.rerank.cross_encoder_model)
        self.llm_reranker = (
            LLMRerankerAdapter(settings.rerank.llm_provider) if settings.rerank.enable_llm else None
        )

    def search(
        self,
        query: str,
        top_k: int,
        mode: SearchMode,
        filters: dict[str, Any] | None = None,
        use_cache: bool = True,
        use_rerank: bool = True,
        debug: bool = False,
    ) -> dict[str, Any]:
        """执行一次完整检索。"""
        normalized_query = normalize_query(query)
        tenant = filters.get("tenant", self.settings.rules.default_tenant) if filters else self.settings.rules.default_tenant
        language = filters.get("language", self.settings.rules.default_language) if filters else self.settings.rules.default_language
        cache_key = self.cache.key_for(normalized_query, filters, tenant, language)
        if use_cache:
            cached = self.cache.get(cache_key, self.registry.current_version)
            if cached:
                cached["cache_hit"] = True
                return cached

        dense_hits: list[SearchHit] = []
        bm25_hits: list[SearchHit] = []
        if mode in {SearchMode.SEMANTIC, SearchMode.HYBRID}:
            dense_hits = self.registry.dense.search(normalized_query, self.settings.retrieval.dense_candidates)
        if mode in {SearchMode.BM25, SearchMode.HYBRID}:
            bm25_hits = self.registry.sparse.search(normalized_query, self.settings.retrieval.bm25_candidates)

        # 先做基础召回，再统一进入过滤和规则处理链路。
        if mode == SearchMode.SEMANTIC:
            hits = dense_hits
        elif mode == SearchMode.BM25:
            hits = bm25_hits
        else:
            hits = fuse_hits(
                dense_hits,
                bm25_hits,
                dense_weight=self.settings.retrieval.fusion_weights["dense"],
                bm25_weight=self.settings.retrieval.fusion_weights["bm25"],
                limit=self.settings.retrieval.fused_candidates,
            )

        hits = pre_filter(hits, filters)
        hits = validity_filter(hits)
        hits = priority_rule_filter(hits, self.settings.rules.source_priority)

        # 只对前若干候选做重排，避免不必要的模型开销。
        rerank_candidates = hits[: self.settings.retrieval.rerank_candidates]
        if use_rerank and rerank_candidates:
            reranked = self.cross_encoder.rerank(normalized_query, rerank_candidates, {"mode": mode.value})
            reranked = apply_rerank_scores(
                reranked,
                fused_weight=self.settings.retrieval.final_score_weights["fused"],
                rerank_weight=self.settings.retrieval.final_score_weights["rerank"],
            )
            tail = hits[self.settings.retrieval.rerank_candidates :]
            hits = reranked + tail

        payload = {
            "query": query,
            "normalized_query": normalized_query,
            "mode": mode.value,
            "top_k": top_k,
            "topic": hits[0].document.topic if hits else None,
            "index_version": self.registry.current_version,
            "cache_hit": False,
            "results": [
                {
                    "id": hit.document.id,
                    "content": hit.document.content,
                    "answer": hit.document.answer,
                    "topic": hit.document.topic,
                    "score": hit.fused_score,
                    "metadata": hit.document.metadata,
                    "source": hit.document.source,
                    "debug": hit.to_dict() if debug else None,
                }
                for hit in hits[:top_k]
            ],
        }
        if use_cache:
            self.cache.set(cache_key, payload)
        return payload

    def similarity(self, query: str, top_k: int = 5) -> dict[str, Any]:
        """返回 query 与现有文档主题的相似度排序。"""
        documents = self.registry.all_documents()
        query_vector = self.registry.vector_processor.encode_query(normalize_query(query))
        ranked = similarity_payload(query_vector, documents, self.registry.vector_processor)[:top_k]
        return {"query": query, "results": ranked}

    def rebuild(self, documents: list[Document]) -> dict[str, Any]:
        """对外暴露的全量重建入口。"""
        version = self.registry.rebuild(documents)
        return {"status": "ok", "index_version": version, "document_count": len(documents)}
