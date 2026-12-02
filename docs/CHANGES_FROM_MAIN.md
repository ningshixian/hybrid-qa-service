# `refactor/arch-governance` 相对 `main` 分支改动总览

> 基线对比：`main` (`6900b41`) -> `refactor/arch-governance`
> 规模统计（排除 `artifacts/`、`*.pyc`、`*.DS_Store`）：**68 个文件变更，+2542 / -730 行**，所有对外 HTTP API 契约与现有功能保持向后兼容。

---

## 一、提交历史脉络（按批次演进）

| Commit | 主题 | 核心内容 |
|---|---|---|
| `1101b60` | `chore` | 建立 `.gitignore`、`pyproject.toml`，清理历史跟踪的运行期产物，隔离测试目录，初始化架构治理文档 |
| `29681c9` | `refactor(core)` | 统一 UTC 时间工具、`core/text.py`、配置路径解析与 `EventBus` Protocol |
| `31594b9` | `refactor(db)` | `session_scope` 事务上下文、级联删除与可注入仓储 |
| `808e091` | `refactor(ingestion)` | 统一 `EventBus` 契约、解除 `ingestion -> db` 跨层依赖、合并 `QAJsonConverter` 逻辑 |
| `169658e` | `refactor(retrieval)` | 共享单主 `InMemoryDocumentStore`、修复 `fuse_hits` 零分与 `filters` 比较崩溃、原子写入相对 `manifest.json` |
| `e738fd4` | `refactor(runtime,api,workers)` | 抽离 `runtime.py` 组合根、解除 `workers -> api` 反向依赖、API 强类型响应模型、修复 Worker 调度与消费 Bug |
| `7237e00` | `test(arch)` | 新增基于 AST 的层级依赖与无环检查，将测试扩充至 25 项 |
| `9e1e166` | `feat(modernize)` | 升级 `kafka-python>=3` 与 `bm25s`、中英双语分词、修复 Python 3.12 `sqlite3` `bindparam` 警告、移除 Compose `version:` |
| `99fce1f` | `feat(modernize)` | 升级默认 RRF / Min-Max 融合、全量淘汰 `pickle`（`.npz`/`.faiss`/`.json` + SHA-256 校验）、Redis 冷却重连、FastAPI `lifespan` |
| `3736557` | `docs` | 新增面试复习与技术深挖指南 [`docs/INTERVIEW_GUIDE.md`](./INTERVIEW_GUIDE.md) |

---

## 二、分模块改动清单

### 1. 架构边界与组合根
- **新增 [`hybrid_qa_service/runtime.py`](../hybrid_qa_service/runtime.py)**：抽出 `ServiceContainer`、`get_container`、`reset_container_cache` 与 `ServiceContainer.close()` 作为唯一装配根。
- **解耦依赖方向**：
  - [`hybrid_qa_service/workers/index_worker.py`](../hybrid_qa_service/workers/index_worker.py) 不再导入 `api/dependencies.py`，改用 `runtime.py` 并复用 `container.event_bus`。
  - [`hybrid_qa_service/ingestion/mysql_etl.py`](../hybrid_qa_service/ingestion/mysql_etl.py) 不再导入 `db/session.py`，支持外部注入 `Engine` 并对 `source_table` 做标识符正则校验。
- **FastAPI 生命周期**：[`hybrid_qa_service/api/app.py`](../hybrid_qa_service/api/app.py) 使用 `@asynccontextmanager` `lifespan` 在 ASGI 启停期管理容器与连接释放，避免模块导入期触发建库建索引副作用。

### 2. Core 单一权威来源（SSOT）与中英双语分词
- **新增 [`hybrid_qa_service/core/text.py`](../hybrid_qa_service/core/text.py)**：统一 `normalize_query` 与 `tokenize_text`，将原来的 4 处分散切词/归一逻辑收敛为英文/数字 `[a-z0-9_]+` + CJK Unigram/Bigram 双语分词。
- **[`hybrid_qa_service/core/models.py`](../hybrid_qa_service/core/models.py)**：统一 `utc_now()`、`ensure_utc()`，新增 `SearchHit.copy_with()` 避免下游纯函数原地污染候选对象。
- **[`hybrid_qa_service/core/config.py`](../hybrid_qa_service/core/config.py) & [`configs/base.yaml`](../configs/base.yaml)**：
  - 新增 `kafka.backend`（将事件总线与 `pathway.enabled` 解耦）、`fusion_strategy`（默认 `rrf`）、`rrf_k`（默认 `60`）与 `Settings.resolved_postgres_url`（SQLite 相对路径绑定 `root_dir`，不再依赖进程工作目录）。
  - 修复单元素列表环境变量（如 `HYBRID_QA_KAFKA__BOOTSTRAP_SERVERS=kafka:9092`）解析崩溃 Bug，清理未使用的配置字段。
- **[`hybrid_qa_service/core/interfaces.py`](../hybrid_qa_service/core/interfaces.py)**：补充 `EventBus` Protocol。

### 3. 混合检索、安全持久化与缓存健壮性
- **融合与重排校准（[`hybrid_qa_service/retrieval/fusion.py`](../hybrid_qa_service/retrieval/fusion.py)）**：
  - 以 **Weighted RRF** 为默认融合策略，新增基于 Min-Max 归一化的 `relative_score` 策略；在 `apply_rerank_scores` 中对 `fused_score` 与 `rerank_score` 执行 Min-Max 归一化后再混合。
  - 修复 `0.0 or ...` 导致的显式零分被覆盖 Bug。
- **全面消除 `pickle`（结合 SHA-256 原子快照）**：
  - [`hybrid_qa_service/retrieval/vector_processor.py`](../hybrid_qa_service/retrieval/vector_processor.py)：`whitening.pkl` -> `whitening.npz`（`np.savez` + `allow_pickle=False`）。
  - [`hybrid_qa_service/retrieval/dense_index.py`](../hybrid_qa_service/retrieval/dense_index.py)：`dense.pkl` -> `dense/{ids.json, embeddings.npz, index.faiss}`（`faiss.write_index` / `read_index`）。
  - [`hybrid_qa_service/retrieval/bm25_index.py`](../hybrid_qa_service/retrieval/bm25_index.py)：由 `rank_bm25` 迁移至 `bm25s`，持久化改为 `bm25/meta.json` + `bm25s` 原生 `.npy`/`.json` 格式，并增加空语料/空查询边界保护。
  - [`hybrid_qa_service/retrieval/service.py`](../hybrid_qa_service/retrieval/service.py)：单主 `InMemoryDocumentStore` 原地 `replace_all`（消除三重 Store 分裂），`rebuild()` 单次编码，相对路径 `manifest.json` 附带各产物 SHA-256 校验和并通过 `os.replace` 原子写入，同时接入 `LLMRerankerAdapter` 与 `audit_hook`。
- **过滤与缓存加固**：
  - [`hybrid_qa_service/retrieval/filters.py`](../hybrid_qa_service/retrieval/filters.py)：修复 `None` / 异构类型在有序比较时的 `TypeError` 崩溃。
  - [`hybrid_qa_service/retrieval/cache.py`](../hybrid_qa_service/retrieval/cache.py)：为 Redis 增加 30 秒断连重连冷却期与异常降级，命中返回浅拷贝避免原地污染缓存。

### 4. 数据库、摄取管道、Workers 与 API 契约
- **数据库层（[`db/session.py`](../hybrid_qa_service/db/session.py)、[`db/models.py`](../hybrid_qa_service/db/models.py)、[`db/repositories.py`](../hybrid_qa_service/db/repositories.py)）**：`session_scope` 改造为自动 `commit/rollback/close` 的 `@contextmanager`；`RetrievalDocumentORM.answers` 补充 `cascade="all, delete-orphan"` 修复按 `source_id` 删除时的外键约束报错；仓储统一注入 `session_factory` 并归一化 UTC 时间戳。
- **摄取与 Worker**：
  - [`hybrid_qa_service/ingestion/kafka_bus.py`](../hybrid_qa_service/ingestion/kafka_bus.py)：对齐 `InMemoryEventBus.consume` 与 `KafkaEventBus.consume` 签名，新增统一工厂 `build_event_bus(settings)`。
  - [`hybrid_qa_service/ingestion/qa_converter.py`](../hybrid_qa_service/ingestion/qa_converter.py)：合并简化与遗留结构展开逻辑（`_expand_variants`），支持遗留 `base_name` 映射 `tenant`，接入 `RulesSection` 默认值，消除 `datetime.utcnow()`。
  - [`hybrid_qa_service/workers/pathway_worker.py`](../hybrid_qa_service/workers/pathway_worker.py)：修复对已归一化事件的重复转换与 `limit` 计数偏差；[`etl_worker.py`](../hybrid_qa_service/workers/etl_worker.py) 改用 `CronTrigger.from_crontab(settings.etl.full_sync_cron)`；`mysql_etl.py` 使用 `bindparam("updated_at", type_=DateTime(timezone=True))` 消除 Python 3.12 SQLite 警告。
- **API 层（[`hybrid_qa_service/api/schemas/`](../hybrid_qa_service/api/schemas/__init__.py) 与 `api/routes/`）**：按资源拆分 Schema（`common.py`、`search.py`、`documents.py`、`admin.py`），为所有路由补齐强类型 Pydantic `response_model` 与 `Annotated[..., Depends(...)]`。

### 5. 依赖、工程工具链与防回归约束
- **依赖与容器配置**：[`requirements.txt`](../requirements.txt) 升级 `kafka-python>=3.0.0,<4`（解决 Python 3.12 无法导入问题）、迁移 `bm25s>=0.3.0,<1`，移除冲突/未使用的 `pathway==0.16.1`；[`docker-compose.yml`](../docker-compose.yml) 移除废弃 `version: "3.9"` 并在 [`.env.example`](../.env.example) / Compose 中显式配置 `HYBRID_QA_KAFKA__BACKEND=kafka`。
- **工具链与仓库卫生**：新增 [`.gitignore`](../.gitignore) 与 [`pyproject.toml`](../pyproject.toml)，清理原 Git 中跟踪的 `artifacts/`、`__pycache__/*.pyc` 与 `.DS_Store`；[`Makefile`](../Makefile) 补充 `typecheck` 与 `check`；[`tests/conftest.py`](../tests/conftest.py) 隔离测试运行产物。
- **自动化验证与防回归**：测试由 13 项扩充至 **28 项全部通过**，[`tests/unit/test_architecture_boundaries.py`](../tests/unit/test_architecture_boundaries.py) 强制检查层间依赖矩阵、无环依赖、`import pickle` 禁令、`datetime.utcnow` 禁令、`kafka` 导入及多环境配置校验。

---

## 三、关联文档索引

- 面试复习与深挖指南：[`docs/INTERVIEW_GUIDE.md`](./INTERVIEW_GUIDE.md)
- 架构边界与状态归属地图：[`docs/architecture/ARCHITECTURE.md`](./architecture/ARCHITECTURE.md)
- 架构演进进度日志：[`docs/architecture/PROGRESS.md`](./architecture/PROGRESS.md)
- 优化任务池：[`docs/architecture/TASK_POOL.md`](./architecture/TASK_POOL.md)
- 架构决策记录：[`ADR-0001`](./architecture/adr/0001-architecture-governance-principles.md) / [`ADR-0002`](./architecture/adr/0002-modern-hybrid-rag-and-runtime-upgrades.md)
