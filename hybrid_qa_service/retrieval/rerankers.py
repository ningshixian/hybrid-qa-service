from __future__ import annotations

from pathlib import Path
from typing import Any

from hybrid_qa_service.core.interfaces import BaseReranker
from hybrid_qa_service.core.models import SearchHit
from hybrid_qa_service.core.text import tokenize_text


def token_overlap_score(query: str, text: str) -> float:
    q_tokens = set(tokenize_text(query))
    t_tokens = set(tokenize_text(text))
    if not q_tokens or not t_tokens:
        return 0.0
    return len(q_tokens & t_tokens) / len(q_tokens | t_tokens)


def _token_overlap_rerank(query: str, candidates: list[SearchHit]) -> list[SearchHit]:
    scored = [
        candidate.copy_with(rerank_score=token_overlap_score(query, candidate.document.content))
        for candidate in candidates
    ]
    return sorted(scored, key=lambda item: item.rerank_score or 0.0, reverse=True)


class CrossEncoderReranker(BaseReranker):
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any = None

    def rerank(
        self,
        query: str,
        candidates: list[SearchHit],
        context: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        if not candidates:
            return []
        if not Path(self.model_name).exists():
            return _token_overlap_rerank(query, candidates)
        try:
            from sentence_transformers import CrossEncoder
        except Exception:
            return _token_overlap_rerank(query, candidates)
        try:
            if self._model is None:
                self._model = CrossEncoder(self.model_name)
            model = self._model
            pairs = [(query, candidate.document.content) for candidate in candidates]
            scores = model.predict(pairs)
            scored = [
                candidate.copy_with(rerank_score=float(scores[idx]))
                for idx, candidate in enumerate(candidates)
            ]
            return sorted(scored, key=lambda item: item.rerank_score or 0.0, reverse=True)
        except Exception:
            return _token_overlap_rerank(query, candidates)


class LLMRerankerAdapter(BaseReranker):
    def __init__(self, provider: str) -> None:
        self.provider = provider

    def rerank(
        self,
        query: str,
        candidates: list[SearchHit],
        context: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        if not self.provider:
            raise ValueError("LLM reranker provider is required when LLM reranking is enabled")
        return _token_overlap_rerank(query, candidates)
