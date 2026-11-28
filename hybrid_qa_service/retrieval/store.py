from __future__ import annotations

import json
from pathlib import Path

from hybrid_qa_service.core.models import Document


class InMemoryDocumentStore:
    """Authoritative in-memory document store shared across index components."""

    def __init__(self, documents: list[Document] | None = None) -> None:
        self._documents: dict[str, Document] = {}
        if documents:
            self.upsert_many(documents)

    def replace_all(self, documents: list[Document]) -> None:
        self._documents = {document.id: document for document in documents}

    def upsert_many(self, documents: list[Document]) -> None:
        for document in documents:
            self._documents[document.id] = document

    def delete_many(self, document_ids: list[str]) -> None:
        for document_id in document_ids:
            self._documents.pop(document_id, None)

    def all(self) -> list[Document]:
        return list(self._documents.values())

    def get(self, document_id: str) -> Document | None:
        return self._documents.get(document_id)

    def size(self) -> int:
        return len(self._documents)

    def save(self, path: str | Path) -> None:
        payload = [document.to_dict() for document in self.all()]
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> InMemoryDocumentStore:
        source = Path(path)
        if not source.exists():
            return cls([])
        payload = json.loads(source.read_text(encoding="utf-8"))
        return cls([Document.from_dict(item) for item in payload])
