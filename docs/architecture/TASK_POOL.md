# Optimization Task Pool & Entropy Inventory

Status legend: `[ ]` pending, `[~]` in progress, `[x]` done, `[!]` needs decision

## Batch 0: Hygiene, Build & Test Isolation
- [x] Add `.gitignore` and remove tracked `.DS_Store`, `__pycache__/*.pyc`, and stale runtime `artifacts/` from git
- [x] Add `pyproject.toml` (canonical `pytest`, `ruff`, `mypy` configuration)
- [x] Remove conflicting/dead `pathway==0.16.1` & `bm25s==0.2.4` from `requirements.txt`
- [x] Isolate `tests/conftest.py` from repo `./artifacts/`

## Batch 1: Core Domain, Time/Text Normalization & Config SSOT
- [x] Create canonical UTC time helpers (`utc_now`, `ensure_utc`) and eliminate `datetime.utcnow()` from core models (remaining call sites cleaned in Batch 3)
- [x] Extract canonical text normalization & tokenization (`core/text.py`)
- [x] Make `core/config.py` resolve relative SQLite DB URLs via `settings.root_dir`, decouple event bus selection from `pathway.enabled`, clean unused config keys, fix single-item list env parsing, and provide `reset_settings_cache()`
- [x] Define clean, accurate port protocols/ABCs in `core/interfaces.py` (`EventBus`, `BaseDenseIndex`, `BaseSparseIndex`, `BaseReranker`)

## Batch 2: Database Layer Decoupling & Transaction Safety
- [x] Convert `db/session.py` `session_scope()` into a true `@contextmanager` with `commit()` / `rollback()` / `close()` and injectable engine/session_factory
- [x] Fix `RetrievalDocumentORM.answers` cascade (`all, delete-orphan`) + migration alignment so `delete_by_source` cannot fail with FK violation
- [x] Inject `session_factory` into all repositories (`db/repositories.py`), normalize UTC datetimes on read, fix `E712`
- [x] Evaluate `QueryAuditRepository` (retained for audit logging contract; `IndexSnapshotORM` retained for Alembic schema parity without speculative repo bloat)

## Batch 3: Ingestion Layer Canonicalization
- [x] Unify `InMemoryEventBus.consume(topic, group_id=...)` and `KafkaEventBus.consume(topic, group_id=...)` signatures under `EventBus`
- [x] Fix `create_event_bus` fallback semantics and add `build_event_bus(settings)` SSOT
- [x] Decouple `MySQLKnowledgeETL` from global `db.session.get_mysql_engine` via engine injection & table name validation
- [x] Canonicalize `QAJsonConverter` shared builder, map legacy `base_name` -> `tenant` fallback, use `RulesSection` defaults instead of hardcoded `"zh"`/`"default"`/`100`/`80`
- [x] Clean `KnowledgeNormalizer` to preserve `occurred_at` and emit clean normalized events/documents

## Batch 4: Retrieval Layer Deep Modules & Bug Fixes
- [x] Fix `HybridIndexRegistry` triple-store divergence (single shared `InMemoryDocumentStore`), double-encoding in `rebuild()`, portable relative manifest resolution, and atomic manifest writes
- [x] Fix `fuse_hits` zero-score falsy bug (`0.0 or ...`) and remove in-place mutation of `SearchHit` inputs across `fusion.py` and `filters.py`
- [x] Fix `filters.py` type-mismatch comparison crash (`None`/date vs str)
- [x] Wire `LLMRerankerAdapter` cleanly in `RetrievalService` when `enable_llm=True` and deduplicate reranker fallback logic
- [x] Prevent in-place mutation of cached payloads in `RetrievalService.search`

## Batch 5: Composition Root, API & Workers Decoupling
- [x] Extract composition root `hybrid_qa_service/runtime.py` (`ServiceContainer`) so `workers` no longer import `api`
- [x] Fix `PathwayWorker` double-conversion bug & `limit` counting bug
- [x] Parse `settings.etl.full_sync_cron` in `ETLWorker` instead of hardcoding `hour="*/6"`
- [x] Add typed Pydantic response schemas in `api/schemas/`, remove dead `BaseResponse`, keep routes thin and `B008`-clean

## Batch 6: Enforceable Architecture & Comprehensive Verification
- [x] Add AST-based layer boundary & cycle-detection tests (`tests/unit/test_architecture_boundaries.py`)
- [x] Expand unit & integration test coverage across DB, workers, ingestion, retrieval, filters, fusion, and API
- [x] Full verification pass (`pytest`, `ruff`, `mypy`) and final audit
