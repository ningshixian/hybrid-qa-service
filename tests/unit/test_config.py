from __future__ import annotations

from pathlib import Path

from hybrid_qa_service.core.config import load_settings


def test_env_override_parses_single_item_lists_and_booleans(monkeypatch) -> None:
    monkeypatch.setenv("HYBRID_QA_KAFKA__BOOTSTRAP_SERVERS", "kafka:9092")
    monkeypatch.setenv("HYBRID_QA_API__CORS_ORIGINS", "https://a.example, https://b.example")
    monkeypatch.setenv("HYBRID_QA_RERANK__ENABLE_LLM", "true")

    settings = load_settings()
    assert settings.kafka.bootstrap_servers == ["kafka:9092"]
    assert settings.api.cors_origins == ["https://a.example", "https://b.example"]
    assert settings.rerank.enable_llm is True


def test_resolved_postgres_url_is_independent_of_cwd(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HYBRID_QA_POSTGRES__URL", "sqlite+pysqlite:///./artifacts/local.db")
    monkeypatch.chdir(tmp_path)

    settings = load_settings()
    expected = (settings.root_dir / "artifacts" / "local.db").resolve()
    assert settings.resolved_postgres_url == f"sqlite+pysqlite:///{expected}"
