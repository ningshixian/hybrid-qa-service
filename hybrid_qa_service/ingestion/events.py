from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def _now() -> datetime:
    return datetime.now(timezone.utc)


class EventOperation(str, Enum):
    UPSERT = "upsert"
    DELETE = "delete"
    REBUILD = "rebuild"


@dataclass
class KnowledgeEvent:
    doc_id: str
    operation: EventOperation
    payload: dict[str, Any]
    source: str
    source_id: str
    occurred_at: datetime = field(default_factory=_now)
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["operation"] = self.operation.value
        payload["occurred_at"] = self.occurred_at.isoformat()
        return payload

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "KnowledgeEvent":
        payload = dict(payload)
        payload["operation"] = EventOperation(payload["operation"])
        payload["occurred_at"] = datetime.fromisoformat(payload["occurred_at"])
        return cls(**payload)

    @classmethod
    def from_json(cls, payload: str) -> "KnowledgeEvent":
        return cls.from_dict(json.loads(payload))
