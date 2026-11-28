from __future__ import annotations

from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.vector_processor import VectorProcessor


def _dedupe_hits(hits: list[SearchHit]) -> dict[str, SearchHit]:
    output: dict[str, SearchHit] = {}
    for hit in hits:
        existing = output.get(hit.document.id)
        if existing is None or hit.fused_score > existing.fused_score:
            output[hit.document.id] = hit.copy_with()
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
        bm25_score = hit.bm25_score if hit.bm25_score is not None else hit.fused_score
        existing = merged.get(hit.document.id)
        if existing is None:
            merged[hit.document.id] = SearchHit(
                document=hit.document,
                fused_score=bm25_score * bm25_weight,
                dense_score=None,
                bm25_score=bm25_score,
                reasons=["bm25"],
            )
            continue
        dense_score = existing.dense_score if existing.dense_score is not None else existing.fused_score
        merged[hit.document.id] = existing.copy_with(
            dense_score=dense_score,
            bm25_score=bm25_score,
            fused_score=dense_score * dense_weight + bm25_score * bm25_weight,
            reasons=sorted(set(existing.reasons + ["bm25", "dense"])),
        )
    for doc_id, hit in merged.items():
        if hit.bm25_score is None and hit.dense_score is not None:
            merged[doc_id] = hit.copy_with(fused_score=hit.dense_score * dense_weight)
        elif hit.dense_score is None and hit.bm25_score is not None:
            merged[doc_id] = hit.copy_with(fused_score=hit.bm25_score * bm25_weight)
    return sorted(merged.values(), key=lambda item: item.fused_score, reverse=True)[:limit]


def apply_rerank_scores(
    hits: list[SearchHit],
    fused_weight: float,
    rerank_weight: float,
) -> list[SearchHit]:
    rescored: list[SearchHit] = []
    for hit in hits:
        if hit.rerank_score is None:
            rescored.append(hit.copy_with())
        else:
            combined_score = hit.fused_score * fused_weight + hit.rerank_score * rerank_weight
            rescored.append(hit.copy_with(fused_score=combined_score))
    return sorted(rescored, key=lambda item: item.fused_score, reverse=True)


def similarity_payload(
    query_vector,
    documents: list[Document],
    vector_processor: VectorProcessor,
) -> list[dict]:
    if not documents:
        return []
    doc_vectors = vector_processor.encode_documents([doc.content for doc in documents])
    scores = doc_vectors @ query_vector
    result = [
        {"topic": document.topic, "content": document.content, "score": float(scores[idx])}
        for idx, document in enumerate(documents)
    ]
    return sorted(result, key=lambda item: item["score"], reverse=True)
