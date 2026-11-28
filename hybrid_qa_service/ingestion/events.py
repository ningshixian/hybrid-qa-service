from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from hybrid_qa_service.core.models import ensure_utc, utc_now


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
    occurred_at: datetime = field(default_factory=utc_now)
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self) -> None:
        normalized = ensure_utc(self.occurred_at)
        self.occurred_at = normalized if normalized is not None else utc_now()

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["operation"] = self.operation.value
        payload["occurred_at"] = self.occurred_at.isoformat()
        return payload

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> KnowledgeEvent:
        data = dict(payload)
        data["operation"] = EventOperation(data["operation"])
        parsed_ts = ensure_utc(data.get("occurred_at"))
        data["occurred_at"] = parsed_ts if parsed_ts is not None else utc_now()
        return cls(**data)

    @classmethod
    def from_json(cls, payload: str) -> KnowledgeEvent:
        return cls.from_dict(json.loads(payload))
