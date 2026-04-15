# Hybrid QA Service

这是一个基于 BERT、FAISS 和 BM25 的混合检索问答系统，提供 FastAPI 服务接口，并集成 MySQL ETL、Kafka 事件总线、Pathway 归一化处理钩子、Redis 缓存以及 PostgreSQL 规范化存储。

> 参考 [ai_semantic-retrieval-framework](https://github.com/ningshixian/ai_semantic-retrieval-framework) 的接口分层、[fastapi-semantic-retrieval](https://github.com/ningshixian/fastapi-semantic-retrieval) 的 FAQ/更新思路，以及 [UNIQA](https://github.com/ningshixian/UNIQA) 的 Document/过滤/检索组件设计。codex 完成重构！
>
> 主链路固定为：MySQL 全量初始化/增量轮询 -> Kafka 原始事件 -> Pathway 归一化与规则合流 -> PostgreSQL 规范化文档表 -> index_worker 维护 FAISS/BM25 -> FastAPI 查询服务做缓存、过滤、融合、重排。

## 项目特点

- 支持 `semantic`、`bm25`、`hybrid` 三种检索模式
- 通过分层 YAML 配置驱动运行时行为
- 提供 MySQL 全量初始化与增量轮询 ETL Worker
- 使用 Kafka 传递原始事件和归一化事件
- 支持 Pathway Worker，并保留纯 Python 回退实现
- 使用 FAISS 构建稠密向量索引，使用 BM25 构建稀疏索引
- 默认使用 CrossEncoder 做重排，并预留 LLM reranker 扩展位
- 支持多阶段 Metadata 过滤与优先级规则增强
- Redis 主缓存 + 本地 LRU 兜底缓存
- 基于 SQLAlchemy + Alembic 管理数据库模型与迁移

## 目录结构

```text
hybrid-qa-service/
├── hybrid_qa_service/
│   ├── api/
│   ├── core/
│   ├── db/
│   ├── ingestion/
│   ├── retrieval/
│   └── workers/
├── configs/
├── data/
├── scripts/
└── tests/
```

## 快速开始

1. 复制 `.env.example` 为 `.env`。
2. 启动本地依赖服务：

```bash
docker compose up -d mysql postgres redis kafka
```

3. 安装依赖并启动 API：

```bash
pip install -r requirements.txt
uvicorn hybrid_qa_service.main:app --reload --port 8080
```

4. 如需启动后台 Worker，可分别执行：

```bash
python -m hybrid_qa_service.workers.etl_worker
python -m hybrid_qa_service.workers.pathway_worker
python -m hybrid_qa_service.workers.index_worker
```

## 核心接口

- `GET /health`
- `POST /v1/search`
- `POST /v1/search/similarity`
- `POST /v1/documents/convert`
- `POST /v1/admin/rebuild`
- `GET /v1/admin/index/status`

## 运行测试

```bash
pytest tests/unit -q
pytest tests/integration -q
```

## 处理链路说明

系统主链路如下：

1. `etl_worker` 从 MySQL 拉取 FAQ/知识条目，生成原始 Kafka 事件。
2. `pathway_worker` 消费原始事件并做标准化、规则合流，然后写入 PostgreSQL 并发送归一化事件。
3. `index_worker` 消费归一化事件，维护 FAISS/BM25 索引及版本化快照。
4. FastAPI 查询服务加载最新索引，执行召回、过滤、融合、重排和缓存命中返回。
