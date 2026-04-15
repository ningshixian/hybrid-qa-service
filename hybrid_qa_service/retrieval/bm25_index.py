from __future__ import annotations

import pickle
import time
from pathlib import Path

from hybrid_qa_service.core.interfaces import BaseSparseIndex
from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore


def _tokenize(text: str) -> list[str]:
    return [token for token in text.lower().replace("?", " ").replace("，", " ").split() if token]


class BM25MicroBatchIndexer(BaseSparseIndex):
    def __init__(
        self,
        store: InMemoryDocumentStore,
        rebuild_interval_seconds: int,
        rebuild_event_threshold: int,
    ):
        self.store = store
        self.rebuild_interval_seconds = rebuild_interval_seconds
        self.rebuild_event_threshold = rebuild_event_threshold
        self.pending_upserts: dict[str, Document] = {}
        self.pending_deletes: set[str] = set()
        self.last_rebuild_at = time.monotonic()
        self._doc_ids: list[str] = []
        self._tokenized_docs: list[list[str]] = []
        self._bm25 = None

    def rebuild(self, documents: list[Document]) -> None:
        self.store = InMemoryDocumentStore(documents)
        self._doc_ids = [document.id for document in documents]
        self._tokenized_docs = [_tokenize(document.content) for document in documents]
        self.pending_upserts = {}
        self.pending_deletes = set()
        self.last_rebuild_at = time.monotonic()
        try:
            from rank_bm25 import BM25Okapi
        except Exception:
            self._bm25 = None
            return
        self._bm25 = BM25Okapi(self._tokenized_docs)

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
        if not self._doc_ids:
            return []
        query_tokens = _tokenize(query)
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

    def persist(self, path: str | Path) -> None:
        payload = {"doc_ids": self._doc_ids, "tokenized_docs": self._tokenized_docs}
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            pickle.dump(payload, handle)

    def load(self, path: str | Path) -> None:
        with Path(path).open("rb") as handle:
            payload = pickle.load(handle)
        self._doc_ids = payload["doc_ids"]
        self._tokenized_docs = payload["tokenized_docs"]
        try:
            from rank_bm25 import BM25Okapi
        except Exception:
            self._bm25 = None
            return
        self._bm25 = BM25Okapi(self._tokenized_docs)
