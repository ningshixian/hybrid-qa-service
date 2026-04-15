from __future__ import annotations

from hybrid_qa_service.core.models import BusinessRule, Document
from hybrid_qa_service.ingestion.events import EventOperation, KnowledgeEvent
from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter


class KnowledgeNormalizer:
    def __init__(self, converter: QAJsonConverter | None = None):
        self.converter = converter or QAJsonConverter()

    def normalize_event(
        self,
        event: KnowledgeEvent,
        rules: list[BusinessRule] | None = None,
    ) -> list[KnowledgeEvent]:
        rules = [rule for rule in (rules or []) if rule.is_active]
        if event.operation == EventOperation.DELETE:
            return [event]

        documents = self.converter.convert_one(event.payload)
        for document in documents:
            self._apply_rules(document, rules)
        return [
            KnowledgeEvent(
                doc_id=document.id,
                operation=EventOperation.UPSERT,
                payload=document.to_dict(),
                source=document.source,
                source_id=document.source_id or document.id,
            )
            for document in documents
        ]

    def _apply_rules(self, document: Document, rules: list[BusinessRule]) -> None:
        base_priority = int(document.metadata.get("priority", 0))
        for rule in rules:
            if rule.rule_type == "priority_boost":
                match_source = rule.config.get("source")
                if match_source and match_source != document.source:
                    continue
                base_priority += int(rule.config.get("boost", 0))
                document.metadata.setdefault("rule_flags", []).append(rule.name)
        document.metadata["priority"] = base_priority
