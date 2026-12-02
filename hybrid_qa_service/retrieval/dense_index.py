from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from hybrid_qa_service.core.interfaces import BaseDenseIndex
from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore
from hybrid_qa_service.retrieval.vector_processor import VectorProcessor


class DenseFaissIndex(BaseDenseIndex):
    """Dense vector index backed by FAISS with pickle-free native serialization."""

    def __init__(self, vector_processor: VectorProcessor, store: InMemoryDocumentStore) -> None:
        self.vector_processor = vector_processor
        self.store = store
        self._ids: list[str] = []
        self._embeddings: np.ndarray = np.zeros((0, 0), dtype=np.float32)
        self._faiss_index: Any = None

    def rebuild(self, documents: list[Document], embeddings: np.ndarray | None = None) -> None:
        self.store.replace_all(documents)
        self._ids = [document.id for document in documents]
        if not documents:
            self._embeddings = np.zeros((0, 0), dtype=np.float32)
            self._faiss_index = None
            return
        if embeddings is not None:
            self._embeddings = embeddings.astype(np.float32)
        else:
            self._embeddings = self.vector_processor.encode_documents([document.content for document in documents])
        self._build_index()

    def upsert(self, documents: list[Document]) -> None:
        self.store.upsert_many(documents)
        self.rebuild(self.store.all())

    def delete(self, document_ids: list[str]) -> None:
        self.store.delete_many(document_ids)
        self.rebuild(self.store.all())

    def search(self, query: str, top_k: int) -> list[SearchHit]:
        if not self._ids or top_k <= 0:
            return []
        query_vector = self.vector_processor.encode_query(query)
        scores, indices = self._search_vectors(query_vector, top_k)
        hits: list[SearchHit] = []
        for idx, score in zip(indices, scores, strict=True):
            if idx < 0 or idx >= len(self._ids):
                continue
            document = self.store.get(self._ids[idx])
            if document is None:
                continue
            hits.append(
                SearchHit(
                    document=document,
                    fused_score=float(score),
                    dense_score=float(score),
                    reasons=["dense"],
                )
            )
        return hits

    @staticmethod
    def _artifact_dir(path: str | Path) -> Path:
        target = Path(path)
        return target.with_suffix("") if target.suffix else target

    def persist(self, path: str | Path) -> list[Path]:
        """Persist embeddings, IDs, and FAISS index without pickle."""
        artifact_dir = self._artifact_dir(path)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        ids_path = artifact_dir / "ids.json"
        emb_path = artifact_dir / "embeddings.npz"
        ids_path.write_text(json.dumps(self._ids, ensure_ascii=False), encoding="utf-8")
        with emb_path.open("wb") as handle:
            np.savez(handle, embeddings=self._embeddings.astype(np.float32))

        written = [ids_path, emb_path]
        if self._faiss_index is not None:
            try:
                import faiss

                faiss_path = artifact_dir / "index.faiss"
                faiss.write_index(self._faiss_index, str(faiss_path))
                written.append(faiss_path)
            except Exception:
                pass
        return written

    def load(self, path: str | Path) -> None:
        """Load embeddings, IDs, and optional native FAISS index without pickle."""
        artifact_dir = self._artifact_dir(path)
        ids_path = artifact_dir / "ids.json"
        emb_path = artifact_dir / "embeddings.npz"
        self._ids = json.loads(ids_path.read_text(encoding="utf-8"))
        with np.load(emb_path, allow_pickle=False) as payload:
            self._embeddings = payload["embeddings"]

        faiss_path = artifact_dir / "index.faiss"
        if faiss_path.exists() and len(self._ids) > 0:
            try:
                import faiss

                self._faiss_index = faiss.read_index(str(faiss_path))
                return
            except Exception:
                self._faiss_index = None

        if len(self._ids) > 0 and self._embeddings.size > 0:
            self._build_index()
        else:
            self._faiss_index = None

    def _build_index(self) -> None:
        try:
            import faiss
        except Exception:
            self._faiss_index = None
            return
        dimension = self._embeddings.shape[1]
        base = faiss.IndexFlatIP(dimension)
        index = faiss.IndexIDMap2(base)
        ids = np.arange(len(self._ids), dtype=np.int64)
        index.add_with_ids(self._embeddings, ids)
        self._faiss_index = index

    def _search_vectors(self, query_vector: np.ndarray, top_k: int) -> tuple[list[float], list[int]]:
        if self._embeddings.size == 0:
            return [], []
        if self._faiss_index is not None:
            scores, indices = self._faiss_index.search(np.asarray([query_vector], dtype=np.float32), top_k)
            return scores[0].tolist(), indices[0].tolist()
        scores = self._embeddings @ query_vector
        indices = np.argsort(scores)[::-1][:top_k]
        return scores[indices].tolist(), indices.tolist()
