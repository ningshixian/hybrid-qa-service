from __future__ import annotations

from pathlib import Path

from hybrid_qa_service.core.models import Document
from hybrid_qa_service.retrieval.dense_index import DenseFaissIndex
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore
from hybrid_qa_service.retrieval.vector_processor import VectorProcessor


def test_dense_index_upsert_delete_and_pickle_free_persistence(tmp_path: Path) -> None:
    store = InMemoryDocumentStore()
    index = DenseFaissIndex(VectorProcessor("missing-model"), store)
    docs = [
        Document(id="1", content="reset password", answer="go settings", topic="account"),
        Document(id="2", content="billing invoice", answer="open billing", topic="finance"),
    ]
    index.rebuild(docs)
    hits = index.search("reset password", 1)
    assert hits[0].document.id == "1"
    index.upsert([Document(id="3", content="ota update", answer="tap update", topic="vehicle")])
    assert index.search("ota update", 1)[0].document.id == "3"
    index.delete(["1"])
    remaining = [hit.document.id for hit in index.search("reset password", 3)]
    assert "1" not in remaining

    persist_dir = tmp_path / "dense"
    written = index.persist(persist_dir)
    assert all(path.suffix != ".pkl" for path in written)

    reloaded = DenseFaissIndex(VectorProcessor("missing-model"), store)
    reloaded.load(persist_dir)
    assert reloaded.search("ota update", 1)[0].document.id == "3"
