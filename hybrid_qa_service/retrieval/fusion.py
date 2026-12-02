from __future__ import annotations

from typing import Literal

from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.vector_processor import VectorProcessor

FusionStrategy = Literal["rrf", "relative_score", "weighted_sum"]


def _dedupe_ranked_hits(hits: list[SearchHit]) -> dict[str, tuple[int, SearchHit]]:
    """Deduplicate hits by document id while preserving best rank (1-based)."""
    sorted_hits = sorted(hits, key=lambda item: item.fused_score, reverse=True)
    output: dict[str, tuple[int, SearchHit]] = {}
    for rank, hit in enumerate(sorted_hits, start=1):
        if hit.document.id not in output:
            output[hit.document.id] = (rank, hit.copy_with())
    return output


def _extract_retriever_score(hit: SearchHit, primary: float | None) -> float:
    return float(primary) if primary is not None else float(hit.fused_score)


def _min_max_normalize(values: list[float]) -> list[float]:
    if not values:
        return []
    low = min(values)
    high = max(values)
    if high > low:
        span = high - low
        return [(value - low) / span for value in values]
    return [1.0 if value > 0.0 else 0.0 for value in values]


def fuse_hits(
    dense_hits: list[SearchHit],
    bm25_hits: list[SearchHit],
    dense_weight: float,
    bm25_weight: float,
    limit: int,
    *,
    strategy: FusionStrategy = "rrf",
    rrf_k: int = 60,
) -> list[SearchHit]:
    """Fuse dense and sparse candidate lists into a single ranked list.

    Defaults to Weighted Reciprocal Rank Fusion (RRF), which is invariant to
    incompatible raw score scales between cosine similarity and BM25.
    """
    dense_map = _dedupe_ranked_hits(dense_hits)
    bm25_map = _dedupe_ranked_hits(bm25_hits)
    all_doc_ids = list(dict.fromkeys([*dense_map.keys(), *bm25_map.keys()]))
    if not all_doc_ids:
        return []

    dense_norm: dict[str, float] = {}
    bm25_norm: dict[str, float] = {}
    if strategy == "relative_score":
        dense_ids = list(dense_map.keys())
        dense_raw = [
            _extract_retriever_score(dense_map[doc_id][1], dense_map[doc_id][1].dense_score)
            for doc_id in dense_ids
        ]
        dense_norm = dict(zip(dense_ids, _min_max_normalize(dense_raw), strict=True))

        bm25_ids = list(bm25_map.keys())
        bm25_raw = [
            _extract_retriever_score(bm25_map[doc_id][1], bm25_map[doc_id][1].bm25_score)
            for doc_id in bm25_ids
        ]
        bm25_norm = dict(zip(bm25_ids, _min_max_normalize(bm25_raw), strict=True))

    fused: list[SearchHit] = []
    for doc_id in all_doc_ids:
        dense_entry = dense_map.get(doc_id)
        bm25_entry = bm25_map.get(doc_id)

        dense_score: float | None = None
        bm25_score: float | None = None
        reasons: list[str] = []
        document: Document

        if dense_entry is not None:
            dense_rank, dense_hit = dense_entry
            dense_score = dense_hit.dense_score if dense_hit.dense_score is not None else dense_hit.fused_score
            document = dense_hit.document
            reasons.append("dense")
        else:
            dense_rank = 0

        if bm25_entry is not None:
            bm25_rank, bm25_hit = bm25_entry
            bm25_score = bm25_hit.bm25_score if bm25_hit.bm25_score is not None else bm25_hit.fused_score
            document = bm25_hit.document
            reasons.append("bm25")
        else:
            bm25_rank = 0

        if strategy == "rrf":
            score = (dense_weight / (rrf_k + dense_rank) if dense_entry is not None else 0.0) + (
                bm25_weight / (rrf_k + bm25_rank) if bm25_entry is not None else 0.0
            )
        elif strategy == "relative_score":
            score = (dense_norm.get(doc_id, 0.0) * dense_weight) + (bm25_norm.get(doc_id, 0.0) * bm25_weight)
        elif strategy == "weighted_sum":
            score = ((dense_score or 0.0) * dense_weight if dense_score is not None else 0.0) + (
                (bm25_score or 0.0) * bm25_weight if bm25_score is not None else 0.0
            )
        else:
            raise ValueError(f"Unsupported fusion strategy: {strategy}")

        fused.append(
            SearchHit(
                document=document,
                fused_score=float(score),
                dense_score=dense_score,
                bm25_score=bm25_score,
                reasons=sorted(set(reasons)),
            )
        )

    return sorted(fused, key=lambda item: item.fused_score, reverse=True)[:limit]


def apply_rerank_scores(
    hits: list[SearchHit],
    fused_weight: float,
    rerank_weight: float,
) -> list[SearchHit]:
    """Combine retrieval fusion scores and reranker scores after min-max normalization."""
    if not hits:
        return []
    if len(hits) == 1:
        hit = hits[0]
        if hit.rerank_score is None:
            return [hit.copy_with()]
        return [hit.copy_with(fused_score=hit.fused_score * fused_weight + hit.rerank_score * rerank_weight)]

    norm_fused = _min_max_normalize([hit.fused_score for hit in hits])
    rerank_indices = [idx for idx, hit in enumerate(hits) if hit.rerank_score is not None]
    rerank_values = [float(hits[idx].rerank_score or 0.0) for idx in rerank_indices]
    norm_rerank_map = dict(zip(rerank_indices, _min_max_normalize(rerank_values), strict=True))

    rescored: list[SearchHit] = []
    for idx, hit in enumerate(hits):
        if idx not in norm_rerank_map:
            rescored.append(hit.copy_with())
        else:
            combined_score = norm_fused[idx] * fused_weight + norm_rerank_map[idx] * rerank_weight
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
