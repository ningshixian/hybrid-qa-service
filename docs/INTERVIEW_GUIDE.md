# Hybrid QA Service 面试复习与技术深挖指南

> 本指南严格对应当前仓库（`refactor/arch-governance` 分支）的真实代码实现与架构规范，旨在帮助你在后端 / AI 工程 / RAG 系统面试中系统、准确、有深度地阐述项目设计、算法选型、工程坑点与演进路线。

---

## 一、项目定位与 2 分钟面试口述模板

### 1. 一句话定位
这是一个面向企业级 FAQ 与知识库场景的**混合检索问答服务（Hybrid QA Service）**，采用「**离线/准实时数据同步管道 + 双路混合召回 + 多阶段业务规则过滤 + 重排融合 + 分级缓存**」架构，兼顾了**零外部依赖本地运行**与**生产级分布式组件（MySQL / PostgreSQL / Kafka / Redis）切换能力**。

### 2. 2 分钟标准开场（STAR / 链路串联）
- **业务痛点**：纯向量检索对专有名词、型号缩写（如 `OTA`）、错误码等精确匹配不敏感；纯关键词检索无法理解同义问法；同时知识库来源异构（新旧 FAQ 结构并存）、需要多租户/有效期/来源优先级控制，且数据源更新后索引必须支持版本化热切换与缓存防脏读。
- **核心架构（两条主链路）**：
  1. **数据同步与索引构建链路**：`ETLWorker` 通过全量 Cron 与 `(updated_at, id)` 联合游标增量拉取 MySQL `source_knowledge` -> 发送原始 `KnowledgeEvent` 到 Kafka `raw_topic` -> `PathwayWorker` 消费后经 `QAJsonConverter`（统一兼容新旧 QA 结构并展开主问/相似问）和 `KnowledgeNormalizer`（叠加数据库动态业务规则 `BusinessRuleORM`），落库 PostgreSQL 并发送到 `normalized_topic` -> `IndexWorker` 消费事件更新 FAISS + `bm25s` 索引并原子发布版本快照。
  2. **在线检索链路**：`POST /v1/search` 请求进入后，先执行查询归一化并查 **Redis + 本地 LRU 双级缓存**（Key 绑定 `index_version` 防脏读）；未命中时并发或分别执行 **FAISS 稠密向量召回**（支持 PCA 白化降维）与 **`bm25s` 稀疏检索**（中英双语 unigram+bigram 分词），通过 **Weighted RRF**（可选 Min-Max Relative Score）融合，再依次经过 **Metadata DSL 预过滤 -> 有效期/状态过滤 -> 来源优先级加权 -> CrossEncoder/LLM 重排与归一化分数混合**，最终返回结果并记录审计日志 `QueryAuditLogORM`。
- **个人工程贡献亮点**：主导了对系统的架构降熵与现代技术栈升级（解耦 `workers -> api` 反向依赖、用 `bm25s` 与 RRF 替代无界分数线性相加及空格分词、彻底移除 `pickle` 改用 SHA-256 校验的 `.npz`/`.faiss`/`.json` 原子快照、升级 `kafka-python>=3` 解决 Python 3.12 兼容问题、引入 FastAPI `lifespan` 与 AST 架构边界自动检测）。

---

## 二、系统架构与模块边界全景

### 1. 数据流与在线链路图

```mermaid
flowchart LR
    subgraph Sync["离线/准实时同步链路"]
        MySQL[(MySQL source_knowledge)] -->|ETLWorker 全量/增量| RawTopic[(EventBus raw_topic)]
        RawTopic -->|PathwayWorker 归一化+规则| PG[(PostgreSQL / SQLite)]
        PG -->|normalized_topic| IndexWorker[IndexWorker]
        IndexWorker -->|原子替换 manifest.json| Snapshot[版本化索引快照]
    end

    subgraph Online["在线检索链路"]
        Client[Client] -->|POST /v1/search| API[FastAPI Routes]
        API --> Cache{QueryCache<br/>LRU + Redis}
        Cache -->|Hit & 版本一致| Client
        Cache -->|Miss| Recall[Dense FAISS + Sparse bm25s]
        Recall --> Fusion[RRF / Relative Score 融合]
        Fusion --> Filter[DSL过滤 -> 有效期 -> 优先级]
        Filter --> Rerank[CrossEncoder / LLM 重排]
        Rerank --> Cache
        Rerank --> Audit[(QueryAuditLogORM)]
        Rerank --> Client
    end
```

### 2. 分层依赖规范（已通过 AST 自动化测试强制约束）

对应 [`docs/architecture/ARCHITECTURE.md`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/docs/architecture/ARCHITECTURE.md) 与 [`tests/unit/test_architecture_boundaries.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/tests/unit/test_architecture_boundaries.py)：

```text
api/  &  workers/          <- 传输层与后台进程入口（互不依赖）
        │
        ▼
    runtime.py             <- 唯一组合根 ServiceContainer（负责装配与生命周期 close）
   ┌────┴────┬─────────┐
   ▼         ▼         ▼
retrieval/ ingestion/  db/ <- 领域子系统（彼此禁止交叉导入）
   └────┬────┴─────────┘
        ▼
      core/                <- 纯配置、领域模型、时间/文本工具、接口协议（零内部反向依赖）
```

> **面试考点：为什么要单独抽出 `runtime.py` 作为组合根？**
> 早期版本中 `workers/index_worker.py` 直接从 `api/dependencies.py` 导入 `get_container()`，导致后台 Worker 反向耦合 HTTP API 层，且 `ServiceContainer.__init__` 在 `main.py` 导入时就触发建表和建索引。抽离 [`runtime.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/runtime.py) 并结合 [`api/app.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/api/app.py) 的 FastAPI `lifespan` 后：`api` 和 `workers` 同级依赖 `runtime`，导入 `main.py` 不再产生重型 I/O 副作用，停机时可统一关闭 Redis 连接与数据库引擎池。

---

## 三、核心技术模块深度拆解

### 1. 稠密向量检索与 Whitening（白化）
- **代码位置**：[`retrieval/vector_processor.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/vector_processor.py)、[`retrieval/dense_index.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/dense_index.py)
- **核心机制**：
  - **编码与兜底**：优先加载本地 `SentenceTransformer`；当模型路径不存在或离线测试时，退化为基于 SHA-256 Token 哈希 + 字符位置编码的 384 维确定性向量（保证无 GPU/无网环境下的 CI 与单测可复现）。
  - **PCA / SVD 白化（Whitening）**：BERT 类句向量常存在「各向异性（Anisotropy）」——向量集中在狭窄锥形空间内导致余弦相似度普遍偏高。`VectorProcessor.fit_whitening` 对文档向量均值中心化后计算协方差矩阵并做 SVD 分解，取前 `whitening_dim=128` 维进行正交变换与方差归一化，既压缩存储（384 维 -> 128 维），又缓解各向异性。
  - **L2 归一化 + `IndexFlatIP`**：归一化后内积（Inner Product）等价于余弦相似度。`DenseFaissIndex` 使用 `faiss.IndexIDMap2(faiss.IndexFlatIP(dim))`，无 FAISS 环境时自动回退到 NumPy 矩阵乘法 `embeddings @ query_vector`。

### 2. 中英双语分词与 `bm25s` 微批索引
- **代码位置**：[`core/text.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/core/text.py)、[`retrieval/bm25_index.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/bm25_index.py)
- **为什么不能用 `.split()`？**
  - 中文词与词之间没有空格，`"如何重置密码？"` 按空格切分只会得到单个整句 Token，导致 `"忘记密码怎么办？"` 与之交集为 0。
  - `tokenize_text()` 使用正则 `[a-z0-9_]+|[\u4e00-\u9fff]+` 提取小写英文/数字词元，并对中文连续片段同时输出 **Unigram（单字）+ 重叠 Bigram（双字）**，无需加载重型分词词典即可让 `"密码"`、`"ota"` 在中英混合问答中精准召回。
- **为什么从 `rank_bm25` 迁移到 `bm25s`？**
  - `rank_bm25` 停更多年且无原生安全持久化；`bm25s` 基于预构建稀疏矩阵打分，速度更快且原生支持无 `pickle` 的 `.npy` + `.json` 存储。
- **微批更新策略（`BM25MicroBatchIndexer`）**：
  - 全量重算 IDF 矩阵有成本，因此增量文档/删除先进入 `pending_upserts` / `pending_deletes` 缓冲队列；当满足 `pending >= bm25_rebuild_event_threshold (200)` 或距上次重建超过 `bm25_rebuild_interval_seconds (30s)` 时，在查询前或显式 `apply_pending()` 触发重建。

### 3. 混合融合（Fusion）与重排分数校准（高频必考）
- **代码位置**：[`retrieval/fusion.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/fusion.py)
- **为什么不能直接 `0.6 * dense_score + 0.4 * bm25_score`？**
  - 稠密余弦相似度有界（`[-1, 1]`），而 BM25 分数无上界（可达到 `10~30+`）且不同 Query 量纲波动极大，直接加权会导致 BM25 彻底主导排序。
- **支持的三种融合策略（默认 `rrf`）**：
  1. **Weighted RRF（默认，`fusion_strategy: rrf`, `rrf_k: 60`）**：
     $$\text{Score}(d) = \frac{w_{\text{dense}}}{k + r_{\text{dense}}(d)} + \frac{w_{\text{bm25}}}{k + r_{\text{bm25}}(d)}$$
     只依赖各路排名 `1..N`，彻底免疫分数尺度差异与异常极大值；`k=60` 平滑头部排名差距，同时保留双路同时命中的叠加奖励。
  2. **Relative Score Fusion（`relative_score`）**：先对每路候选集合分别做 Query 内 Min-Max 归一化到 `[0, 1]`（处理 `max == min` 退化情况），再按权重相加，适合确信某一路高置信分数差距需要保留的场景。
  3. **Weighted Sum（`weighted_sum`）**：保留原始分数线性加权（修复了早期 `score or fallback` 把 `0.0` 当假值的 Bug）。
- **重排阶段（`apply_rerank_scores`）**：
  - 只取前 `rerank_candidates=20` 条送入 `CrossEncoderReranker`（或开启 `enable_llm=True` 时的 `LLMRerankerAdapter`），控制精排延迟。
  - CrossEncoder 输出的是无界 logit，而 RRF 分数在 `0.01~0.03` 区间，因此 `apply_rerank_scores` 对当前批次的 `fused_score` 与 `rerank_score` 分别做 Min-Max 归一化后再按 `0.3 / 0.7` 加权组合。

### 4. 多阶段过滤与业务规则引擎
- **代码位置**：[`retrieval/filters.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/filters.py)、[`ingestion/normalizer.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/ingestion/normalizer.py)
- **过滤链路顺序**：
  1. `pre_filter`：支持递归布尔 DSL（`AND` / `OR` / `NOT` 与嵌套条件 `field` / `operator` / `value`，如 `meta.category == "account"`），对 `None` 和不可比较的混合类型做了安全保护，避免抛出 `TypeError`。
  2. `validity_filter`：剔除 `is_active=False`、`status != 1` 以及不在 `[valid_from, valid_to]` UTC 有效期内的文档。
  3. `priority_rule_filter`：在检索排序阶段将文档静态 `priority` 与配置中的 `source_priority`（`manual: 120`, `mysql_faq: 100`, `mysql_knowledge: 80`）以 `/ 1000.0` 微调加分（不原地修改输入 `SearchHit`）。
- **准入期规则叠加**：`KnowledgeNormalizer` 在入库前读取数据库 `BusinessRuleORM`（如 `priority_boost`），动态提升特定来源文档的 `priority` 并打上幂等 `rule_flags`。

### 5. 数据摄取、断点续传与一致性保障
- **代码位置**：[`ingestion/mysql_etl.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/ingestion/mysql_etl.py)、[`ingestion/qa_converter.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/ingestion/qa_converter.py)、[`db/repositories.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/db/repositories.py)
- **联合游标防漏读**：增量 SQL 使用 `WHERE updated_at > :updated_at OR (updated_at = :updated_at AND id > :last_pk) ORDER BY updated_at ASC, id ASC LIMIT :limit`，避免同一时间戳批量更新跨页时漏读或重复消费；Checkpoint 持久化在 `sync_checkpoints` 表中。
- **主问/相似问展开与级联删除**：
  - `QAJsonConverter` 统一适配简化 FAQ 格式（`standard_question`）与遗留知识库格式（`question_content` + `answer_content_list`），展开为多个检索 `Document`，并共享 `source_id = qa_group_id`。
  - 源数据软删除（`is_deleted=1`）会发出 `EventOperation.DELETE` 事件，`RetrievalDocumentRepository.delete_by_source` 和 `HybridIndexRegistry.delete_by_source` 按 `source_id` 清理全部衍生子问，且 ORM 配置了 `cascade="all, delete-orphan"` 防止子表 `document_answers` 触发外键约束异常。
- **双模式事件总线**：[`ingestion/kafka_bus.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/ingestion/kafka_bus.py) 定义统一的 `EventBus` 契约，本地开发默认 `memory`（`InMemoryEventBus`），生产配置 `kafka`（`KafkaEventBus`），均统一实现 `publish(topic, event)` 与 `consume(topic, group_id=...)`。

### 6. 安全持久化、原子热切换与双级缓存
- **代码位置**：[`retrieval/service.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/service.py)、[`retrieval/cache.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/cache.py)
- **无 `pickle` 快照与原子切换**：
  - 每次全量或增量变更写入新目录 `<indexes_dir>/<version>/`（含 `documents.json`、`dense/{ids.json, embeddings.npz, index.faiss}`、`bm25/{meta.json, bm25s/*}`），计算所有文件 SHA-256 写入临时文件 `manifest.json.tmp` 后再 `os.replace()` 原子覆盖 `manifest.json`，避免读到半写入索引。
- **缓存一致性与雪崩/故障降级**：
  - 缓存 Key 由 `sha256(normalized_query | sorted_filters | tenant | language)` 生成，Payload 内携带 `index_version`。读取时若缓存版本不等于当前 `registry.current_version`，直接视为未命中，实现**索引更新即缓存自动失效**。
  - Redis 故障时通过 `LocalLRUCache` 兜底，并设置 30 秒重连冷却期，避免每次查询都阻塞等待 Redis 超时；命中缓存返回浅拷贝 `{**cached, "cache_hit": True}`，避免污染本地缓存字典。

---

## 四、项目配置与对外契约速查

| 接口 / 配置 | 关键细节 |
|---|---|
| `GET /health` | 返回服务名、版本、当前激活的 `index_version` |
| `POST /v1/search` | 支持 `mode` (`semantic`/`bm25`/`hybrid`)、`top_k` (`1..50`)、`filters`、`use_cache`、`use_rerank`、`debug` |
| `POST /v1/search/similarity` | 返回与全库文档的纯向量相似度排序 |
| `POST /v1/documents/convert` | 将简化/遗留 QA JSON 批量转换为规范 `Document` 列表 |
| `POST /v1/admin/rebuild` | 支持传自定义 `items` 或默认从 `data/demo_qa.json` 全量重建并发布新快照 |
| `GET /v1/admin/index/status` | 返回 `index_version`、`document_count`、`manifest_path` |
| 分层配置覆盖链 | `configs/base.yaml` -> `configs/{APP_ENV}.yaml` -> `HYBRID_QA_<SECTION>__<KEY>` 环境变量 |

---

## 五、高频面试深挖问题与高分作答思路

### Q1：混合检索为什么要做「双路召回 + RRF 融合 + CrossEncoder 重排」的三段式架构？直接全库用 CrossEncoder 不行吗？
- **答**：这是典型的**漏斗型检索架构（Recall -> Fusion -> Rerank）**，核心权衡是**精度 vs 延迟**：
  1. **双路召回（Bi-Encoder + BM25）**：向量与倒排索引都可以离线预计算文档表征，在线耗时在毫秒级，但 Bi-Encoder 缺失 Query 与 Doc 的 Token 级细粒度交互，BM25 缺失语义理解。各自召回 Top-50 互补盲区。
  2. **RRF 融合**：把语义与字面两路不同量纲的结果无参合并收敛到 `fused_candidates=40`。
  3. **CrossEncoder 重排**：将 Query 和 Doc 拼接同时输入 Transformer 做交叉注意力（Cross-Attention），交互精度最高，但每次需要 $O(N)$ 次前向推理无法离线算，因此只截断前 `rerank_candidates=20` 条精排。

### Q2：你们项目里的 PCA 白化（Whitening）解决什么问题？有什么副作用或适用边界？
- **答**：
  - **解决问题**：预训练 BERT/MiniLM 句向量存在各向异性，不同句子嵌入在空间中挤在少数主导方向上，白化通过减均值 + 协方差白化变换使各维度去相关且方差为 1，并支持降维（`whitening_dim=128`），在缺乏微调标注数据时常能改善语义区分度与存储体积。
  - **适用边界**：白化依赖语料分布估计协方差（代码中样本数 `< 2` 会跳过）；在专门用对比学习（如 BGE、E5）充分对齐过余弦空间的现代 Embedding 模型上，白化增益有限甚至可能破坏已校准空间，因此项目中将其设计为可插拔、随索引重建按需生成的参数文件（`whitening.npz`），不强绑定在线编码逻辑。

### Q3：如果线上知识库从几千条增长到 100 万条，当前的 `DenseFaissIndex` 和单机同步架构会遇到什么瓶颈？怎么演进？
- **答（体现演进思维）**：
  1. **索引结构瓶颈**：当前 `IndexFlatIP` 是暴力精确内积（$O(N \cdot d)$）且全量常驻内存。百万级需升级为 `IndexIVFFlat`、`IndexIVFPQ` 或 `IndexHNSWFlat`（用召回率微降换取亚线性检索延迟，或迁移至 Qdrant / Milvus 等独立向量数据库）。
  2. **多进程/多实例版本同步**：当前 `IndexWorker` 更新本地磁盘 `manifest.json`，若 API 有多个 Pod 副本，需引入共享对象存储（S3/OSS）+ Redis Pub/Sub（或轮询 `manifest` 版本号）通知 API 实例热加载新快照，且快照写入需配合旧版本保留策略与后台清理（GC）。
  3. **全量重建阻塞**：当前 `upsert` / `delete` 会触发 `DenseFaissIndex.rebuild` 全量重编码或全量重建，大规模下应仅对增量文档编码并通过 `IndexIDMap2.add_with_ids` / `remove_ids` 做局部增量更新。

### Q4：你们用什么机制保证「MySQL 源库 -> PostgreSQL -> 索引 -> 缓存」之间的数据最终一致性？
- **答**：
  1. **ETL 断点一致性**：采用 `(updated_at, id)` 联合游标排序读取并记录 `SyncCheckpointORM`，避免漏读同时间戳数据；且只有在事件发布成功后才推进 Checkpoint。
  2. **幂等性**：`Document.generate_id(qa_group_id, content)` 基于内容做确定性 SHA-256，下游 PostgreSQL `upsert_many` 与 `InMemoryDocumentStore` 均以 `id` 幂等覆盖；`source_id` 关联一组主/相似问，删除时按 `source_id` 整组级联清理。
  3. **索引与缓存一致性**：索引快照通过临时文件 + `os.replace` 原子切换，缓存读取校验 `cached["index_version"] == registry.current_version`，索引版本一变，旧缓存自动穿透失效，不需要高成本的全量 `KEYS/SCAN` 删缓存。

### Q5：你在重构和升级这个项目时，解决过哪些印象最深的真实 Bug 或架构坑？
可以顺畅讲出本仓库真实修复过的 4 个具体案例：
1. **Triple Store 内存漂移与双重编码**：原先 `HybridIndexRegistry`、`DenseFaissIndex` 和 `BM25MicroBatchIndexer` 在 `rebuild()` 时各自 `new` 了新的 `InMemoryDocumentStore`，导致后续增量更新三份内存状态分裂；且 `rebuild()` 对文档编码了两次。修复为单主 `InMemoryDocumentStore` 原地 `replace_all()` + 单次编码复用。
2. **EventBus 接口签名不一致导致的隐性崩溃**：`InMemoryEventBus.consume(topic)` 与 `KafkaEventBus.consume(topic, group_id)` 参数不一致，且 `IndexWorker` 自己另建了一个内存总线实例，导致本地模式下无法消费事件。通过定义 `EventBus` Protocol 与统一 `build_event_bus(settings)` 彻底收敛。
3. **Python 3.12 兼容性与反序列化安全**：`kafka-python==2.0.2` 在 Python 3.12 直接报 `kafka.vendor.six.moves` 缺失；`sqlite3` 对 `text()` 中的裸 `datetime` 报弃用警告；索引产物用 `pickle` 存在 RCE 风险。升级至 `kafka-python>=3`、为 `bindparam` 指定 `DateTime(timezone=True)`、全部持久化改用无 `pickle` 格式并加 SHA-256 校验。
4. **`fuse_hits` 零分 Falsy Bug 与融合量纲失真**：原先 `hit.bm25_score or hit.fused_score` 会把合法的 `0.0` 分数误覆盖，且未归一化直接加权；升级为显式 `is not None` 判断与默认 **Weighted RRF**。

### Q6：如何防止后续多个开发者或 AI Agent 并行开发时把架构再次改乱？
- **答**：靠**可机检的防回归约束（Enforceable Architecture）**而非口头约定：
  - [`pyproject.toml`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/pyproject.toml) 统一配置 `ruff`（含 import 排序 `I`、Bugbear `B`）和 `mypy`（静态类型全覆盖 49 个源文件）。
  - [`tests/unit/test_architecture_boundaries.py`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/tests/unit/test_architecture_boundaries.py) 通过 Python `ast` 解析所有源码，在每次 CI/pytest 运行时自动检测：**层间依赖矩阵**、**全图无循环依赖（DFS）**、**禁止 `import pickle`**、**禁止废弃 `datetime.utcnow`** 以及**全环境 YAML 配置校验**。

---

## 六、诚实边界说明（面试回答的“安全护栏”）

在面试中**切忌过度包装未实现的能力**，遇到深挖时应清晰区分「当前已落地实现」与「预留扩展/生产演进」：
1. **模型推理与离线兜底**：当前仓库默认配置指向 HuggingFace 模型名，在无本地模型权重目录时，`VectorProcessor` 与 `CrossEncoderReranker` 会自动回退到确定性哈希嵌入与词重叠打分以保证服务与测试可离线运行；生产接入真实向量/精排效果需挂载本地模型权重或接入推理服务。
2. **LLM Reranker 扩展位**：[`LLMRerankerAdapter`](file:///Users/ningshixian/Desktop/项目代码/hybrid-qa-service✔/.worktrees/arch-governance/hybrid_qa_service/retrieval/rerankers.py) 目前是符合 `BaseReranker` 契约的适配器桩位（验证 `provider` 配置并执行兜底打分），尚未接入具体大模型 HTTP API 调用。
3. **Pathway Worker 实现形态**：`pathway_worker.py` 目前采用纯 Python 事件消费与规则合流实现（在 `requirements.txt` 清理了与 Pydantic 2.10 冲突的旧版 `pathway==0.16.1` 依赖），保留流式归一化扩展结构。
4. **未包含的基准**：当前 28 项自动化测试覆盖单元测试、组件集成、API 契约与架构边界，但仓库尚未包含大规模数据集的离线检索评测（Recall@K / MRR / NDCG）与高并发压测报告——如果面试官问 QPS 或线上 Recall，要坦诚说明并给出评估方案设计思路（如构造 Query-Doc 黄金评测集计算 MRR@10 / NDCG@10，用 Locust/k6 压测 P99）。

---

## 七、考前 15 分钟快速实操核对

在工作树根目录执行以下命令，可一次性确认所有工程规范、类型安全与 28 项核心测试链路：

```bash
# 运行代码规范检查、静态类型检查与完整测试套件
.venv/bin/python -m ruff check .
.venv/bin/python -m mypy hybrid_qa_service
.venv/bin/python -m pytest tests -v

# 启动本地 API（冷启动自动加载 data/demo_qa.json 构建初始索引）
.venv/bin/python -m uvicorn hybrid_qa_service.main:app --reload --port 8080
```
