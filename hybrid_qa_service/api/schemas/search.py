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


class SimilarityRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=20)


class ConvertDocumentsRequest(BaseModel):
    items: list[dict[str, Any]]


class RebuildRequest(BaseModel):
    items: list[dict[str, Any]] | None = None
