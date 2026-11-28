# ADR-0001: Layered Architecture, Single Source of Truth, and Composition Root

- **Status**: Accepted
- **Date**: 2026-11-28

## Context
The initial codebase had cross-layer violations (`workers/index_worker.py` importing `api/dependencies.py`, `ingestion/mysql_etl.py` importing `db/session.py`), global `@lru_cache` singletons coupling tests and runtime components, duplicate or conflicting implementations (`InMemoryEventBus.consume` vs `KafkaEventBus.consume` signature mismatch, `PathwayWorker` double-converting documents), and runtime artifacts tracked in Git.

## Decision
1. Enforce strict acyclic layering: `core` -> `{db, ingestion, retrieval}` -> `runtime` -> `{api, workers}`.
2. Centralize dependency wiring in `hybrid_qa_service/runtime.py`, removing `workers -> api` and `ingestion -> db` imports.
3. Enforce layer boundaries and cycle freedom via an AST-based automated test in `tests/unit/test_architecture_boundaries.py`.
4. Keep external HTTP API payloads and worker pipelines backward-compatible while strengthening internal contracts with typed schemas and protocols.
