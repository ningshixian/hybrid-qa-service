# Architecture Map & Boundaries

## Layer Hierarchy & Allowed Dependency Direction

```text
api/  &  workers/          (Transport & Worker entrypoints)
        │
        ▼
    runtime.py             (Composition root & lifecycle wiring)
   ┌────┴────┬─────────┐
   ▼         ▼         ▼
retrieval/ ingestion/  db/ (Domain subsystems; no cross-imports)
   └────┬────┴─────────┘
        ▼
      core/                (Pure config, domain models, text/time utils, ports)
```

### Enforceable Layer Rules
1. `core` MUST NOT import `api`, `db`, `ingestion`, `retrieval`, `workers`, or `runtime`.
2. `db`, `ingestion`, and `retrieval` MUST only depend on `core` (and stdlib/third-party packages) — no cross-imports between them, and no imports from `api`, `workers`, or `runtime`.
3. `workers` MUST NOT import `api`.
4. `api` MUST NOT import `workers`.
5. No circular imports across any modules in `hybrid_qa_service`.

## State Ownership Map

| State / Resource | Authoritative Owner | Persistence / Scope |
|---|---|---|
| Runtime configuration | `core.config.Settings` | YAML (`configs/base.yaml` + `{APP_ENV}.yaml`) + `HYBRID_QA_` env overrides |
| Normalized QA documents & rules | `db` (`RetrievalDocumentORM`, `BusinessRuleORM`, `SyncCheckpointORM`, `QueryAuditLogORM`) | PostgreSQL / SQLite via SQLAlchemy + Alembic |
| In-memory doc store & index snapshots | `retrieval.service.HybridIndexRegistry` | `InMemoryDocumentStore` + `<manifest_dir>/<version>/` snapshots |
| Query response cache | `retrieval.cache.QueryCache` | Local LRU + optional Redis, keyed by `(normalized_query, filters, tenant, language)` and scoped by `index_version` |
| Event transport | `ingestion.kafka_bus.EventBus` (`KafkaEventBus` / `InMemoryEventBus`) | Kafka topics or in-memory queues |

## External Contracts (Preserved)
- `GET /health`
- `POST /v1/search`
- `POST /v1/search/similarity`
- `POST /v1/documents/convert`
- `POST /v1/admin/rebuild`
- `GET /v1/admin/index/status`
