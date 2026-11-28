from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Iterator, Protocol

from hybrid_qa_service.core.models import Document, SearchHit


class EventBus(Protocol):
    """Transport contract for publishing and consuming domain events."""

    def publish(self, topic: str, event: Any) -> None: ...

    def consume(self, topic: str, group_id: str | None = None) -> Iterator[Any]: ...


class BaseReranker(ABC):
    @abstractmethod
    def rerank(
        self,
        query: str,
        candidates: list[SearchHit],
        context: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        raise NotImplementedError


class BaseDenseIndex(ABC):
    @abstractmethod
    def rebuild(self, documents: list[Document]) -> None:
        raise NotImplementedError

    @abstractmethod
    def upsert(self, documents: list[Document]) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete(self, document_ids: list[str]) -> None:
        raise NotImplementedError

    @abstractmethod
    def search(self, query: str, top_k: int) -> list[SearchHit]:
        raise NotImplementedError


class BaseSparseIndex(ABC):
    @abstractmethod
    def rebuild(self, documents: list[Document]) -> None:
        raise NotImplementedError

    @abstractmethod
    def queue_documents(self, documents: list[Document]) -> None:
        raise NotImplementedError

    @abstractmethod
    def queue_deletes(self, document_ids: list[str]) -> None:
        raise NotImplementedError

    @abstractmethod
    def search(self, query: str, top_k: int) -> list[SearchHit]:
        raise NotImplementedError
