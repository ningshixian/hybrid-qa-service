from hybrid_qa_service.core.models import Document
from hybrid_qa_service.retrieval.bm25_index import BM25MicroBatchIndexer
from hybrid_qa_service.retrieval.store import InMemoryDocumentStore


def test_bm25_microbatch_rebuild_trigger():
    store = InMemoryDocumentStore([Document(id="1", content="reset password", answer="go settings", topic="account")])
    index = BM25MicroBatchIndexer(store, rebuild_interval_seconds=999, rebuild_event_threshold=2)
    index.rebuild(store.all())
    index.queue_documents([Document(id="2", content="ota update", answer="tap update", topic="vehicle")])
    assert index.should_rebuild() is False
    index.queue_documents([Document(id="3", content="billing invoice", answer="open billing", topic="finance")])
    assert index.should_rebuild() is True
    index.apply_pending()
    assert index.search("ota update", 2)[0].document.id == "2"
