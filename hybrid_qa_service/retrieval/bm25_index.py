from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from hybrid_qa_service.core.interfaces import BaseSparseIndex
from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.core.text import tokenize_text
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore


class BM25MicroBatchIndexer(BaseSparseIndex):
    """Sparse BM25 index backed by bm25s with pickle-free persistence."""

    def __init__(
        self,
        store: InMemoryDocumentStore,
        rebuild_interval_seconds: int,
        rebuild_event_threshold: int,
    ) -> None:
        self.store = store
        self.rebuild_interval_seconds = rebuild_interval_seconds
        self.rebuild_event_threshold = rebuild_event_threshold
        self.pending_upserts: dict[str, Document] = {}
        self.pending_deletes: set[str] = set()
        self.last_rebuild_at = time.monotonic()
        self._doc_ids: list[str] = []
        self._tokenized_docs: list[list[str]] = []
        self._bm25: Any = None

    def rebuild(self, documents: list[Document]) -> None:
        self.store.replace_all(documents)
        self._doc_ids = [document.id for document in documents]
        self._tokenized_docs = [tokenize_text(document.content) for document in documents]
        self.pending_upserts = {}
        self.pending_deletes = set()
        self.last_rebuild_at = time.monotonic()
        self._init_bm25()

    def queue_documents(self, documents: list[Document]) -> None:
        for document in documents:
            self.pending_upserts[document.id] = document
            self.pending_deletes.discard(document.id)

    def queue_deletes(self, document_ids: list[str]) -> None:
        for document_id in document_ids:
            self.pending_upserts.pop(document_id, None)
            self.pending_deletes.add(document_id)

    def should_rebuild(self) -> bool:
        pending_events = len(self.pending_upserts) + len(self.pending_deletes)
        if pending_events >= self.rebuild_event_threshold:
            return True
        return (time.monotonic() - self.last_rebuild_at) >= self.rebuild_interval_seconds and pending_events > 0

    def apply_pending(self) -> None:
        if not self.pending_upserts and not self.pending_deletes:
            return
        self.store.upsert_many(list(self.pending_upserts.values()))
        self.store.delete_many(list(self.pending_deletes))
        self.rebuild(self.store.all())

    def search(self, query: str, top_k: int) -> list[SearchHit]:
        if self.should_rebuild():
            self.apply_pending()
        if not self._doc_ids or top_k <= 0:
            return []
        query_tokens = tokenize_text(query)
        if not query_tokens:
            return []
        if self._bm25 is not None:
            scores = self._bm25.get_scores(query_tokens)
        else:
            scores = [self._fallback_score(query_tokens, tokens) for tokens in self._tokenized_docs]
        ranked = sorted(enumerate(scores), key=lambda item: item[1], reverse=True)[:top_k]
        hits: list[SearchHit] = []
        for idx, score in ranked:
            document = self.store.get(self._doc_ids[idx])
            if document is None:
                continue
            hits.append(
                SearchHit(
                    document=document,
                    fused_score=float(score),
                    bm25_score=float(score),
                    reasons=["bm25"],
                )
            )
        return hits

    @staticmethod
    def _fallback_score(query_tokens: list[str], doc_tokens: list[str]) -> float:
        if not query_tokens or not doc_tokens:
            return 0.0
        overlap = sum(1 for token in query_tokens if token in doc_tokens)
        return overlap / len(doc_tokens)

    @staticmethod
    def _artifact_dir(path: str | Path) -> Path:
        target = Path(path)
        return target.with_suffix("") if target.suffix else target

    def persist(self, path: str | Path) -> list[Path]:
        """Persist BM25 metadata and bm25s matrices without pickle."""
        artifact_dir = self._artifact_dir(path)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        meta_path = artifact_dir / "meta.json"
        payload = {"doc_ids": self._doc_ids, "tokenized_docs": self._tokenized_docs}
        meta_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        written = [meta_path]
        if self._bm25 is not None:
            bm25s_dir = artifact_dir / "bm25s"
            self._bm25.save(str(bm25s_dir))
            written.extend(sorted(item for item in bm25s_dir.iterdir() if item.is_file()))
        return written

    def load(self, path: str | Path) -> None:
        """Load BM25 metadata and bm25s matrices without pickle."""
        artifact_dir = self._artifact_dir(path)
        meta_path = artifact_dir / "meta.json"
        payload = json.loads(meta_path.read_text(encoding="utf-8"))
        self._doc_ids = payload["doc_ids"]
        self._tokenized_docs = payload["tokenized_docs"]
        bm25s_dir = artifact_dir / "bm25s"
        if bm25s_dir.exists() and any(self._tokenized_docs):
            try:
                import bm25s

                self._bm25 = bm25s.BM25.load(str(bm25s_dir), mmap=False)
                return
            except Exception:
                pass
        self._init_bm25()

    def _init_bm25(self) -> None:
        if not self._tokenized_docs or not any(self._tokenized_docs):
            self._bm25 = None
            return
        try:
            import bm25s
        except Exception:
            self._bm25 = None
            return
        retriever = bm25s.BM25()
        retriever.index(self._tokenized_docs, show_progress=False)
        self._bm25 = retriever
