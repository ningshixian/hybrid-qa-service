from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SearchMode(str, Enum):
    SEMANTIC = "semantic"
    BM25 = "bm25"
    HYBRID = "hybrid"


@dataclass
class Document:
    id: str
    content: str
    answer: str
    topic: str
    metadata: dict[str, Any] = field(default_factory=dict)
    score: float | None = None
    dense_vector: list[float] | None = None
    source: str = "manual"
    source_id: str | None = None
    updated_at: datetime = field(default_factory=utc_now)
    is_active: bool = True

    def __post_init__(self) -> None:
        if not self.id:
            self.id = self.generate_id(self.content, self.source_id or self.topic)
        if self.source_id is None:
            self.source_id = self.id
        if isinstance(self.updated_at, str):
            self.updated_at = datetime.fromisoformat(self.updated_at)

    @staticmethod
    def generate_id(*parts: str) -> str:
        joined = "||".join(parts)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["updated_at"] = self.updated_at.isoformat()
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Document":
        return cls(**payload)


@dataclass
class SearchHit:
    document: Document
    fused_score: float
    rerank_score: float | None = None
    dense_score: float | None = None
    bm25_score: float | None = None
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document": self.document.to_dict(),
            "fused_score": self.fused_score,
            "rerank_score": self.rerank_score,
            "dense_score": self.dense_score,
            "bm25_score": self.bm25_score,
            "reasons": self.reasons,
        }


@dataclass
class BusinessRule:
    id: str
    name: str
    rule_type: str
    config: dict[str, Any]
    priority: int = 100
    is_active: bool = True


@dataclass
class QueryAuditEntry:
    query: str
    mode: SearchMode
    filters: dict[str, Any] | None
    top_k: int
    response_payload: dict[str, Any]
    cache_hit: bool
    created_at: datetime = field(default_factory=utc_now)

    def to_json(self) -> str:
        payload = asdict(self)
        payload["created_at"] = self.created_at.isoformat()
        payload["mode"] = self.mode.value
        return json.dumps(payload, ensure_ascii=False)
