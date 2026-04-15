from __future__ import annotations

from pathlib import Path
from typing import Any

from hybrid_qa_service.core.interfaces import BaseReranker
from hybrid_qa_service.core.models import SearchHit


def _token_overlap_score(query: str, text: str) -> float:
    q_tokens = set(query.lower().split())
    t_tokens = set(text.lower().split())
    if not q_tokens or not t_tokens:
        return 0.0
    return len(q_tokens & t_tokens) / len(q_tokens | t_tokens)


class CrossEncoderReranker(BaseReranker):
    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model = None

    def rerank(
        self,
        query: str,
        candidates: list[SearchHit],
        context: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        if not candidates:
            return candidates
        if not Path(self.model_name).exists():
            return self._fallback(query, candidates)
        try:
            from sentence_transformers import CrossEncoder
        except Exception:
            return self._fallback(query, candidates)
        try:
            if self._model is None:
                self._model = CrossEncoder(self.model_name)
            pairs = [(query, candidate.document.content) for candidate in candidates]
            scores = self._model.predict(pairs)
            for idx, candidate in enumerate(candidates):
                candidate.rerank_score = float(scores[idx])
            return sorted(candidates, key=lambda item: item.rerank_score or 0.0, reverse=True)
        except Exception:
            return self._fallback(query, candidates)

    def _fallback(self, query: str, candidates: list[SearchHit]) -> list[SearchHit]:
        for candidate in candidates:
            candidate.rerank_score = _token_overlap_score(query, candidate.document.content)
        return sorted(candidates, key=lambda item: item.rerank_score or 0.0, reverse=True)


class LLMRerankerAdapter(BaseReranker):
    def __init__(self, provider: str):
        self.provider = provider

    def rerank(
        self,
        query: str,
        candidates: list[SearchHit],
        context: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        if not self.provider:
            raise ValueError("LLM reranker provider is required when LLM reranking is enabled")
        for candidate in candidates:
            candidate.rerank_score = _token_overlap_score(query, candidate.document.content)
        return sorted(candidates, key=lambda item: item.rerank_score or 0.0, reverse=True)
