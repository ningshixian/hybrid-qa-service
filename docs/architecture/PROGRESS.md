# Architecture Governance Progress Log

## Baseline Assessment (2026-11-28)
- Isolated git worktree created on branch `refactor/arch-governance` from `6900b41`.
- Baseline tests: 13 passed in 2.49s (with 19 deprecation/library warnings, plus dirtying tracked `artifacts/`).
- Baseline `ruff check .`: 2 errors (`F401` unused import in `api/dependencies.py`, `E712` in `db/repositories.py`).
- Baseline `mypy hybrid_qa_service`: 10 errors across 7 files (`kafka`, `sentence_transformers`, `rank_bm25`, `yaml`, `faiss`, `apscheduler` + `None` callables).
- Dependency resolution check: `requirements.txt` had conflicting `pathway==0.16.1` (`pydantic<2.10`) vs `pydantic==2.10.2`.

## Completed Batches
- **Batch 0 (Hygiene, Tooling & Test Isolation)**:
  - Added `.gitignore` and untracked `.DS_Store`, `__pycache__/*.pyc`, and stale runtime `artifacts/`.
  - Added `pyproject.toml` with canonical `pytest`, `ruff`, and `mypy` configuration.
  - Removed conflicting/unused `pathway==0.16.1` and `bm25s==0.2.4` from `requirements.txt`.
  - Isolated `tests/conftest.py` using temporary artifacts/DB paths so tests never pollute repo state.
  - Created initial architecture map, state ownership map, ADR-0001, and optimization task pool.
  - Verification: `pytest tests` -> 13 passed in 0.40s.
- **Batch 1 (Core Domain, Text/Time SSOT, Interfaces & Config)**:
  - Added `ensure_utc()` and `SearchHit.copy_with()` in `core/models.py`.
  - Added canonical `normalize_query()` and `tokenize_text()` in `core/text.py`.
  - Added `EventBus` Protocol in `core/interfaces.py`.
  - Cleaned `core/config.py` and `configs/*.yaml`: added `kafka.backend`, `Settings.resolved_postgres_url`, `load_settings()`/`reset_settings_cache()`, fixed single-item list env override parsing (`_LIST_ENV_KEYS`), and removed dead config keys.
  - Verification: `pytest tests` -> 13 passed in 0.38s; `core` passes `ruff` and `mypy`.
- **Batch 2 (Database Layer Decoupling & Transaction Safety)**:
  - Converted `db/session.py` `session_scope()` to a transactional `@contextmanager` and added explicit `create_postgres_engine`, `create_mysql_engine`, `create_session_factory`, `reset_db_caches`.
  - Fixed `RetrievalDocumentORM.answers` cascade (`all, delete-orphan`) and timezone-aware `DateTime(timezone=True)` columns.
  - Added `session_factory` injection across all repositories (`RetrievalDocumentRepository`, `BusinessRuleRepository`, `CheckpointRepository`, `QueryAuditRepository`), normalized UTC timestamps on read, and resolved ruff `E712`.
  - Updated `migrations/env.py` to use `settings.resolved_postgres_url`.
  - Verification: `db` & `migrations` pass `ruff` and `mypy`; `pytest tests` -> 13 passed.
- **Batch 3 (Ingestion Layer Canonicalization)**:
  - Unified `InMemoryEventBus.consume(topic, group_id=None)` and `KafkaEventBus.consume(topic, group_id=None)` under `EventBus` and added `build_event_bus(settings)`.
  - Decoupled `MySQLKnowledgeETL` from `db.session` via injectable `Engine`, identifier validation, and UTC timestamp normalization.
  - Unified `QAJsonConverter` variant expansion (`_expand_variants`), eliminated `datetime.utcnow()`, mapped legacy `base_name` -> `tenant`, and wired `RulesSection` defaults.
  - Updated `KnowledgeNormalizer` to preserve `occurred_at`, handle `REBUILD`, and avoid duplicate `rule_flags`.
  - Verification: `ingestion` passes `ruff` and `mypy`; `pytest tests` -> 13 passed in 0.36s.
- **Batch 4 (Retrieval Layer Deep Modules & Bug Fixes)**:
  - Unified `HybridIndexRegistry` around a single shared `InMemoryDocumentStore`, removed double-encoding on `rebuild()`, resolved snapshots relative to manifest dir with atomic `os.replace`, and persisted portable manifest paths.
  - Fixed `fuse_hits` zero-score falsy bug (`0.0 or ...`), removed in-place `SearchHit` mutation across `fusion.py`, `filters.py`, and `rerankers.py`.
  - Hardened `filters.py` ordered comparisons against `None` and mixed/unorderable types.
  - Shared canonical `tokenize_text` across `VectorProcessor`, `BM25MicroBatchIndexer`, and `rerankers.py`; wired `LLMRerankerAdapter` and `audit_hook` in `RetrievalService`.
  - Verification: `retrieval` passes `ruff` and `mypy`; `pytest tests` -> 13 passed.
- **Batch 5 (Composition Root, API & Workers Decoupling)**:
  - Extracted `hybrid_qa_service/runtime.py` (`ServiceContainer`, `get_container`, `reset_container_cache`) as the composition root; `IndexWorker` now depends on `runtime` instead of `api`.
  - Wired `QueryAuditRepository` via `RetrievalService.audit_hook` in `ServiceContainer`.
  - Added typed Pydantic response models (`HealthResponse`, `SearchResponse`, `SimilarityResponse`, `ConvertDocumentsResponse`, `RebuildResponse`, `IndexStatusResponse`) and `Annotated[..., Depends(...)]` across all routes.
  - Fixed `PathwayWorker` double-conversion bug & raw-event `limit` counting; fixed `IndexWorker` unconnected `InMemoryEventBus`; wired `CronTrigger.from_crontab(settings.etl.full_sync_cron)` in `ETLWorker`.
  - Verification: `ruff check .` (0 errors), `mypy hybrid_qa_service` (0 errors in 47 files), `pytest tests` -> 13 passed in 0.42s.
