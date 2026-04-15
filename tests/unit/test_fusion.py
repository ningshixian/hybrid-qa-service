from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.fusion import apply_rerank_scores, fuse_hits


def test_fuse_and_rerank_scores():
    doc_a = Document(id="a", content="reset password", answer="go settings", topic="account")
    doc_b = Document(id="b", content="ota update", answer="tap update", topic="vehicle")
    dense_hits = [SearchHit(document=doc_a, fused_score=0.9, dense_score=0.9, reasons=["dense"])]
    bm25_hits = [
        SearchHit(document=doc_a, fused_score=0.4, bm25_score=0.4, reasons=["bm25"]),
        SearchHit(document=doc_b, fused_score=0.8, bm25_score=0.8, reasons=["bm25"]),
    ]
    fused = fuse_hits(dense_hits, bm25_hits, dense_weight=0.6, bm25_weight=0.4, limit=10)
    assert fused[0].document.id == "a"
    fused[0].rerank_score = 0.1
    fused[1].rerank_score = 0.9
    reranked = apply_rerank_scores(fused, fused_weight=0.3, rerank_weight=0.7)
    assert reranked[0].document.id == "b"
