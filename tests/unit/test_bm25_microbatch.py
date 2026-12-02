from __future__ import annotations

from pathlib import Path

from hybrid_qa_service.core.models import Document
from hybrid_qa_service.retrieval.bm25_index import BM25MicroBatchIndexer
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore


def test_bm25_microbatch_rebuild_trigger(tmp_path: Path) -> None:
    store = InMemoryDocumentStore([Document(id="1", content="reset password", answer="go settings", topic="account")])
    index = BM25MicroBatchIndexer(store, rebuild_interval_seconds=999, rebuild_event_threshold=2)
    index.rebuild(store.all())
    index.queue_documents([Document(id="2", content="ota update", answer="tap update", topic="vehicle")])
    assert index.should_rebuild() is False
    index.queue_documents([Document(id="3", content="billing invoice", answer="open billing", topic="finance")])
    assert index.should_rebuild() is True
    index.apply_pending()
    assert index.search("ota update", 2)[0].document.id == "2"

    # Persist & reload without pickle
    persist_dir = tmp_path / "bm25"
    written = index.persist(persist_dir)
    assert all(path.suffix != ".pkl" for path in written)

    reloaded = BM25MicroBatchIndexer(store, rebuild_interval_seconds=999, rebuild_event_threshold=2)
    reloaded.load(persist_dir)
    assert reloaded.search("ota update", 2)[0].document.id == "2"
    assert reloaded.search("", 2) == []


def test_bm25_supports_bilingual_cjk_tokenization() -> None:
    docs = [
        Document(id="1", content="如何重置密码？", answer="进入安全中心重置。", topic="account"),
        Document(id="2", content="车辆 OTA 如何升级？", answer="联网后点击系统升级。", topic="vehicle"),
    ]
    store = InMemoryDocumentStore(docs)
    index = BM25MicroBatchIndexer(store, rebuild_interval_seconds=999, rebuild_event_threshold=10)
    index.rebuild(docs)

    zh_hits = index.search("忘记密码怎么办？", 2)
    assert zh_hits[0].document.id == "1"

    mixed_hits = index.search("怎样进行 OTA 更新？", 2)
    assert mixed_hits[0].document.id == "2"
