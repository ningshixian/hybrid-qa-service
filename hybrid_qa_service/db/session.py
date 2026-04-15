from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from hybrid_qa_service.core.config import get_settings


@lru_cache(maxsize=1)
def get_postgres_engine():
    settings = get_settings()
    if settings.postgres.url.startswith("sqlite:///"):
        db_path = settings.postgres.url.replace("sqlite:///", "", 1)
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(settings.postgres.url, future=True)


@lru_cache(maxsize=1)
def get_mysql_engine():
    settings = get_settings()
    return create_engine(settings.mysql.url, future=True)


@lru_cache(maxsize=1)
def get_session_factory():
    return sessionmaker(bind=get_postgres_engine(), autoflush=False, autocommit=False, future=True)


def session_scope() -> Session:
    return get_session_factory()()
