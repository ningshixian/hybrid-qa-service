# ADR-0002: Modern Hybrid RAG Fusion, Pickle-Free Artifacts, CJK Tokenization, and ASGI Lifespan

- **Status**: Accepted
- **Date**: 2026-12-02

## Context
A second-pass audit combining codebase verification and 2025–2026 ecosystem standards identified several outdated or broken technical choices:
1. `kafka-python==2.0.2` fails at import time on Python 3.12+ with `ModuleNotFoundError: No module named 'kafka.vendor.six.moves'`.
2. Raw linear weighted sum (`dense * 0.6 + bm25 * 0.4`) mixed unbounded BM25 scores with bounded cosine similarities, and `apply_rerank_scores` mixed CrossEncoder logits with fusion scores without normalization.
3. Whitespace splitting left Chinese QA sentences as single monolithic tokens in BM25 and token-overlap reranking.
4. `pickle` was used for `dense.pkl`, `bm25.pkl`, and `whitening.pkl`, creating arbitrary-code-execution risk and version fragility.
5. FastAPI initialized heavy indexes and DB engines at module import time without a `lifespan` cleanup hook, `docker-compose.yml` used the obsolete `version:` key, and `mysql_etl.py` triggered Python 3.12's `sqlite3` `DeprecationWarning` on raw `datetime` binds.

## Decision
1. Upgrade `kafka-python` to `>=3.0.0,<4` (official Python 3.12+ compatible upstream line) and migrate `rank_bm25` to `bm25s>=0.3.0,<1`.
2. Default hybrid fusion to **Weighted Reciprocal Rank Fusion (RRF)** (`k=60`, configurable `relative_score` min-max normalization or `weighted_sum`) and min-max normalize scores before final rerank blending.
3. Upgrade `core.text.tokenize_text` to bilingual ASCII alphanumeric + CJK unigram/bigram tokenization.
4. Replace all `pickle` persistence with `faiss.write_index` / `np.savez(allow_pickle=False)` / `bm25s` native artifacts / JSON, protected by SHA-256 checksums in `manifest.json` and enforced by AST test.
5. Adopt FastAPI `@asynccontextmanager` `lifespan` for startup/shutdown resource management, remove obsolete `version:` from `docker-compose.yml`, and bind `updated_at` explicitly with SQLAlchemy `DateTime(timezone=True)`.
