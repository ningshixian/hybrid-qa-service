from __future__ import annotations

from hybrid_qa_service.core.models import Document, SearchHit


def _dedupe_hits(hits: list[SearchHit]) -> dict[str, SearchHit]:
    output: dict[str, SearchHit] = {}
    for hit in hits:
        existing = output.get(hit.document.id)
        if existing is None or (hit.fused_score > existing.fused_score):
            output[hit.document.id] = hit
    return output


def fuse_hits(
    dense_hits: list[SearchHit],
    bm25_hits: list[SearchHit],
    dense_weight: float,
    bm25_weight: float,
    limit: int,
) -> list[SearchHit]:
    merged = _dedupe_hits(dense_hits)
    for hit in bm25_hits:
        existing = merged.get(hit.document.id)
        if existing is None:
            merged[hit.document.id] = SearchHit(
                document=hit.document,
                fused_score=(hit.bm25_score or hit.fused_score) * bm25_weight,
                dense_score=None,
                bm25_score=hit.bm25_score or hit.fused_score,
                reasons=["bm25"],
            )
            continue
        dense_score = existing.dense_score or existing.fused_score
        bm25_score = hit.bm25_score or hit.fused_score
        existing.dense_score = dense_score
        existing.bm25_score = bm25_score
        existing.fused_score = dense_score * dense_weight + bm25_score * bm25_weight
        existing.reasons = sorted(set(existing.reasons + ["bm25", "dense"]))
    for hit in merged.values():
        if hit.bm25_score is None and hit.dense_score is not None:
            hit.fused_score = hit.dense_score * dense_weight
        if hit.dense_score is None and hit.bm25_score is not None:
            hit.fused_score = hit.bm25_score * bm25_weight
    return sorted(merged.values(), key=lambda item: item.fused_score, reverse=True)[:limit]


def apply_rerank_scores(
    hits: list[SearchHit],
    fused_weight: float,
    rerank_weight: float,
) -> list[SearchHit]:
    for hit in hits:
        if hit.rerank_score is None:
            continue
        hit.fused_score = hit.fused_score * fused_weight + hit.rerank_score * rerank_weight
    return sorted(hits, key=lambda item: item.fused_score, reverse=True)


def similarity_payload(query_vector, documents: list[Document], vector_processor) -> list[dict]:
    doc_vectors = vector_processor.encode_documents([doc.content for doc in documents])
    scores = doc_vectors @ query_vector
    result = []
    for idx, document in enumerate(documents):
        result.append({"topic": document.topic, "content": document.content, "score": float(scores[idx])})
    return sorted(result, key=lambda item: item["score"], reverse=True)
