from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from hybrid_qa_service.core.config import Settings
from hybrid_qa_service.core.models import Document, QueryAuditEntry, SearchHit, SearchMode
from hybrid_qa_service.core.text import normalize_query
from hybrid_qa_service.retrieval.bm25_index import BM25MicroBatchIndexer
from hybrid_qa_service.retrieval.cache import QueryCache
from hybrid_qa_service.retrieval.dense_index import DenseFaissIndex
from hybrid_qa_service.retrieval.filters import pre_filter, priority_rule_filter, validity_filter
from hybrid_qa_service.retrieval.fusion import (
    FusionStrategy,
    apply_rerank_scores,
    fuse_hits,
    similarity_payload,
)
from hybrid_qa_service.retrieval.rerankers import CrossEncoderReranker, LLMRerankerAdapter
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore
from hybrid_qa_service.retrieval.vector_processor import VectorProcessor

logger = logging.getLogger(__name__)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class HybridIndexRegistry:
    """Manages active dense/sparse indexes and checksum-verified atomic snapshots."""

    def __init__(self, settings: Settings) -> None:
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
        self.indexes_dir = self.manifest_path.parent
        self.load_latest()

    def rebuild(self, documents: list[Document]) -> str:
        """Full index rebuild with single-pass encoding and atomic snapshot publication."""
        self.store.replace_all(documents)
        transformed_vectors = None
        if documents:
            raw_vectors = self.vector_processor.encode_raw([document.content for document in documents])
            self.vector_processor.fit_whitening(raw_vectors)
            whitening_path = self.settings.resolve_path(self.settings.training.whitening_path)
            self.vector_processor.save_whitening(whitening_path)
            transformed_vectors = self.vector_processor.transform_and_normalize(raw_vectors)
        self.dense.rebuild(documents, embeddings=transformed_vectors)
        self.sparse.rebuild(documents)
        self.current_version = self._snapshot()
        return self.current_version

    def upsert(self, documents: list[Document]) -> str:
        """Incrementally upsert documents across shared store, dense, and sparse indexes."""
        if not documents:
            return self.current_version
        self.store.upsert_many(documents)
        self.dense.upsert(documents)
        self.sparse.queue_documents(documents)
        self.sparse.apply_pending()
        self.current_version = self._snapshot()
        return self.current_version

    def delete_by_source(self, source_id: str) -> str:
        """Delete all expanded child documents matching a source_id."""
        document_ids = [document.id for document in self.store.all() if document.source_id == source_id]
        if not document_ids:
            return self.current_version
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

    def _resolve_snapshot_dir(self, payload: dict[str, Any]) -> Path:
        raw_dir = payload.get("version_dir") or payload["version"]
        candidate = Path(raw_dir)
        if candidate.is_absolute():
            if candidate.exists():
                return candidate
            return self.indexes_dir / str(payload["version"])
        return (self.indexes_dir / candidate).resolve()

    @staticmethod
    def _verify_checksums(version_dir: Path, checksums: dict[str, str]) -> bool:
        for rel_path, expected_digest in checksums.items():
            target = (version_dir / rel_path).resolve()
            if not target.exists() or _sha256_file(target) != expected_digest:
                logger.warning("Snapshot integrity check failed for %s", target)
                return False
        return True

    def load_latest(self) -> None:
        """Restore the latest persisted index snapshot from the manifest."""
        if not self.manifest_path.exists():
            return
        payload = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        version_dir = self._resolve_snapshot_dir(payload)
        checksums = payload.get("checksums")
        if isinstance(checksums, dict) and not self._verify_checksums(version_dir, checksums):
            return
        docs_store = InMemoryDocumentStore.load(version_dir / "documents.json")
        if docs_store.size() == 0:
            return
        self.store.replace_all(docs_store.all())
        whitening_path = self.settings.resolve_path(self.settings.training.whitening_path)
        if whitening_path.exists():
            self.vector_processor.load_whitening(whitening_path)
        dense_dir = version_dir / "dense"
        if (dense_dir / "embeddings.npz").exists():
            self.dense.load(dense_dir)
        else:
            self.dense.rebuild(self.store.all())
        bm25_dir = version_dir / "bm25"
        if (bm25_dir / "meta.json").exists():
            self.sparse.load(bm25_dir)
        else:
            self.sparse.rebuild(self.store.all())
        self.current_version = str(payload["version"])

    def _snapshot(self) -> str:
        """Persist current indexes in pickle-free formats and atomically update manifest."""
        version = uuid4().hex
        version_dir = self.indexes_dir / version
        version_dir.mkdir(parents=True, exist_ok=True)
        docs_path = version_dir / "documents.json"
        self.store.save(docs_path)
        dense_files = self.dense.persist(version_dir / "dense")
        sparse_files = self.sparse.persist(version_dir / "bm25")

        checksums = {
            str(file_path.relative_to(version_dir)): _sha256_file(file_path)
            for file_path in [docs_path, *dense_files, *sparse_files]
        }
        manifest = {
            "version": version,
            "version_dir": version,
            "document_count": self.store.size(),
            "checksums": checksums,
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.manifest_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.manifest_path)
        return version


class RetrievalService:
    """Orchestrates query normalization, caching, hybrid recall, filtering, and reranking."""

    def __init__(
        self,
        settings: Settings,
        registry: HybridIndexRegistry,
        cache: QueryCache,
        audit_hook: Callable[[QueryAuditEntry], None] | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.cache = cache
        self.audit_hook = audit_hook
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
        """Execute a full retrieval pipeline."""
        started = time.perf_counter()
        normalized_query = normalize_query(query)
        tenant = (
            str(filters.get("tenant", self.settings.rules.default_tenant))
            if filters
            else self.settings.rules.default_tenant
        )
        language = (
            str(filters.get("language", self.settings.rules.default_language))
            if filters
            else self.settings.rules.default_language
        )
        cache_key = self.cache.key_for(normalized_query, filters, tenant, language)
        if use_cache:
            cached = self.cache.get(cache_key, self.registry.current_version)
            if cached:
                result = {**cached, "cache_hit": True}
                self._emit_audit(query, mode, filters, top_k, result, cache_hit=True, started=started)
                return result

        dense_hits: list[SearchHit] = []
        bm25_hits: list[SearchHit] = []
        if mode in {SearchMode.SEMANTIC, SearchMode.HYBRID}:
            dense_hits = self.registry.dense.search(normalized_query, self.settings.retrieval.dense_candidates)
        if mode in {SearchMode.BM25, SearchMode.HYBRID}:
            bm25_hits = self.registry.sparse.search(normalized_query, self.settings.retrieval.bm25_candidates)

        if mode == SearchMode.SEMANTIC:
            hits = dense_hits
        elif mode == SearchMode.BM25:
            hits = bm25_hits
        else:
            strategy: FusionStrategy = self.settings.retrieval.fusion_strategy
            hits = fuse_hits(
                dense_hits,
                bm25_hits,
                dense_weight=self.settings.retrieval.fusion_weights["dense"],
                bm25_weight=self.settings.retrieval.fusion_weights["bm25"],
                limit=self.settings.retrieval.fused_candidates,
                strategy=strategy,
                rrf_k=self.settings.retrieval.rrf_k,
            )

        hits = pre_filter(hits, filters)
        hits = validity_filter(hits)
        hits = priority_rule_filter(hits, self.settings.rules.source_priority)

        rerank_candidates = hits[: self.settings.retrieval.rerank_candidates]
        if use_rerank and rerank_candidates:
            active_reranker = self.llm_reranker or self.cross_encoder
            reranked = active_reranker.rerank(normalized_query, rerank_candidates, {"mode": mode.value})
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
        self._emit_audit(query, mode, filters, top_k, payload, cache_hit=False, started=started)
        return payload

    def _emit_audit(
        self,
        query: str,
        mode: SearchMode,
        filters: dict[str, Any] | None,
        top_k: int,
        payload: dict[str, Any],
        *,
        cache_hit: bool,
        started: float,
    ) -> None:
        if self.audit_hook is None:
            return
        latency_ms = (time.perf_counter() - started) * 1000.0
        self.audit_hook(
            QueryAuditEntry(
                query=query,
                mode=mode,
                filters=filters,
                top_k=top_k,
                response_payload=payload,
                cache_hit=cache_hit,
                latency_ms=latency_ms,
            )
        )

    def similarity(self, query: str, top_k: int = 5) -> dict[str, Any]:
        """Rank existing documents by cosine similarity to the query."""
        documents = self.registry.all_documents()
        query_vector = self.registry.vector_processor.encode_query(normalize_query(query))
        ranked = similarity_payload(query_vector, documents, self.registry.vector_processor)[:top_k]
        return {"query": query, "results": ranked}

    def rebuild(self, documents: list[Document]) -> dict[str, Any]:
        """Rebuild all retrieval indexes from the supplied documents."""
        version = self.registry.rebuild(documents)
        return {"status": "ok", "index_version": version, "document_count": len(documents)}
