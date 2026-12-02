from __future__ import annotations

import re

_TOKEN_CHUNK_PATTERN = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]+")


def normalize_query(query: str) -> str:
    """Normalize query text for stable cache keys and retrieval."""
    return " ".join(query.strip().lower().split())


def tokenize_text(text: str) -> list[str]:
    """Tokenize bilingual CJK and alphanumeric text for sparse retrieval and reranking.

    Extracts lowercase ASCII alphanumeric tokens and, for CJK spans, emits both
    character unigrams and overlapping bigrams so Chinese queries match without
    requiring heavy external dictionary startup.
    """
    tokens: list[str] = []
    for chunk in _TOKEN_CHUNK_PATTERN.findall(text.lower()):
        if chunk.isascii():
            tokens.append(chunk)
            continue
        chars = list(chunk)
        tokens.extend(chars)
        if len(chars) > 1:
            tokens.extend(chars[idx] + chars[idx + 1] for idx in range(len(chars) - 1))
    return tokens
