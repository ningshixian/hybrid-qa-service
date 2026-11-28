from __future__ import annotations

import re

_PUNCTUATION_PATTERN = re.compile(r"[?？,，.。!！:：;；]+")


def normalize_query(query: str) -> str:
    """Normalize query text for stable cache keys and retrieval."""
    return " ".join(query.strip().lower().split())


def tokenize_text(text: str) -> list[str]:
    """Tokenize text consistently across sparse retrieval, fallback vectors, and reranking."""
    cleaned = _PUNCTUATION_PATTERN.sub(" ", text.lower())
    return [token for token in cleaned.split() if token]
