from __future__ import annotations

from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.fusion import apply_rerank_scores, fuse_hits


def test_fuse_rrf_and_rerank_scores() -> None:
    doc_a = Document(id="a", content="reset password", answer="go settings", topic="account")
    doc_b = Document(id="b", content="ota update", answer="tap update", topic="vehicle")
    dense_hits = [SearchHit(document=doc_a, fused_score=0.9, dense_score=0.9, reasons=["dense"])]
    bm25_hits = [
        SearchHit(document=doc_a, fused_score=14.0, bm25_score=14.0, reasons=["bm25"]),
        SearchHit(document=doc_b, fused_score=18.0, bm25_score=18.0, reasons=["bm25"]),
    ]
    fused = fuse_hits(dense_hits, bm25_hits, dense_weight=0.6, bm25_weight=0.4, limit=10, strategy="rrf", rrf_k=60)
    assert fused[0].document.id == "a"
    assert dense_hits[0].fused_score == 0.9

    scored = [
        fused[0].copy_with(rerank_score=-2.0),
        fused[1].copy_with(rerank_score=6.0),
    ]
    reranked = apply_rerank_scores(scored, fused_weight=0.3, rerank_weight=0.7)
    assert reranked[0].document.id == "b"


def test_fuse_relative_score_normalizes_incompatible_scales() -> None:
    doc_a = Document(id="a", content="reset password", answer="go settings", topic="account")
    doc_b = Document(id="b", content="ota update", answer="tap update", topic="vehicle")
    dense_hits = [
        SearchHit(document=doc_a, fused_score=0.95, dense_score=0.95, reasons=["dense"]),
        SearchHit(document=doc_b, fused_score=0.20, dense_score=0.20, reasons=["dense"]),
    ]
    bm25_hits = [
        SearchHit(document=doc_b, fused_score=25.0, bm25_score=25.0, reasons=["bm25"]),
        SearchHit(document=doc_a, fused_score=20.0, bm25_score=20.0, reasons=["bm25"]),
    ]
    fused = fuse_hits(
        dense_hits,
        bm25_hits,
        dense_weight=0.7,
        bm25_weight=0.3,
        limit=10,
        strategy="relative_score",
    )
    assert fused[0].document.id == "a"


def test_fuse_hits_preserves_explicit_zero_scores() -> None:
    doc_a = Document(id="a", content="reset password", answer="go settings", topic="account")
    dense_hits = [SearchHit(document=doc_a, fused_score=0.5, dense_score=0.0, reasons=["dense"])]
    bm25_hits = [SearchHit(document=doc_a, fused_score=0.8, bm25_score=0.0, reasons=["bm25"])]
    fused = fuse_hits(dense_hits, bm25_hits, dense_weight=0.6, bm25_weight=0.4, limit=10, strategy="weighted_sum")
    assert fused[0].dense_score == 0.0
    assert fused[0].bm25_score == 0.0
    assert fused[0].fused_score == 0.0
