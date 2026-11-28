from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=50)
    mode: str = Field(default="hybrid", pattern="^(semantic|bm25|hybrid)$")
    filters: dict[str, Any] | None = None
    use_cache: bool = True
    use_rerank: bool = True
    debug: bool = False


class SearchResultItem(BaseModel):
    id: str
    content: str
    answer: str
    topic: str
    score: float
    metadata: dict[str, Any]
    source: str
    debug: dict[str, Any] | None = None


class SearchResponse(BaseModel):
    query: str
    normalized_query: str
    mode: str
    top_k: int
    topic: str | None = None
    index_version: str
    cache_hit: bool
    results: list[SearchResultItem]


class SimilarityRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=20)


class SimilarityHit(BaseModel):
    topic: str
    content: str
    score: float


class SimilarityResponse(BaseModel):
    query: str
    results: list[SimilarityHit]


class ConvertDocumentsRequest(BaseModel):
    items: list[dict[str, Any]]


class RebuildRequest(BaseModel):
    items: list[dict[str, Any]] | None = None
