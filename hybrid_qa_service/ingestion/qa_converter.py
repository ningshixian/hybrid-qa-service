from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hybrid_qa_service.core.config import RulesSection
from hybrid_qa_service.core.models import Document, utc_now


@dataclass(frozen=True)
class _QuestionVariant:
    content: str
    is_main: bool
    is_active: bool = True
    extra_metadata: dict[str, Any] | None = None


class QAJsonConverter:
    """Convert supported FAQ/knowledge JSON payloads into canonical Document lists.

    Supports:
    1. Simplified FAQ schema: `standard_question` / `similar_questions` / `answer`
    2. Legacy knowledge schema: `question_content` / `similar_question_list` / `answer_content_list`
    """

    def __init__(self, rules: RulesSection | None = None) -> None:
        self.rules = rules or RulesSection()

    def convert_many(self, items: list[dict[str, Any]]) -> list[Document]:
        """Convert a batch of QA items into Documents."""
        documents: list[Document] = []
        for item in items:
            documents.extend(self.convert_one(item))
        return documents

    def convert_one(self, item: dict[str, Any]) -> list[Document]:
        """Auto-detect input schema and convert into canonical Documents."""
        if "standard_question" in item:
            return self._convert_simplified(item)
        return self._convert_legacy(item)

    def _base_metadata(
        self,
        *,
        category: str,
        source: str,
        priority: int,
        language: str,
        tenant: str,
        valid_from: str | None = None,
        valid_to: str | None = None,
        status: int = 1,
        rule_flags: list[str] | None = None,
        tags: list[str] | None = None,
        qa_group_id: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "category": category,
            "tags": list(tags or []),
            "tenant": tenant,
            "language": language,
            "priority": priority,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "status": status,
            "rule_flags": list(rule_flags or []),
            "qa_group_id": qa_group_id,
            "source": source,
        }
        if extra:
            payload.update(extra)
        return payload

    def _expand_variants(
        self,
        *,
        qa_group_id: str,
        source: str,
        topic: str,
        answer: str,
        base_metadata: dict[str, Any],
        variants: list[_QuestionVariant],
    ) -> list[Document]:
        now = utc_now()
        documents: list[Document] = []
        for variant in variants:
            if not variant.content:
                continue
            metadata = {**base_metadata, "is_main_question": variant.is_main}
            if variant.extra_metadata:
                metadata.update(variant.extra_metadata)
            documents.append(
                Document(
                    id=Document.generate_id(qa_group_id, variant.content),
                    content=variant.content,
                    answer=answer,
                    topic=topic,
                    metadata=metadata,
                    source=source,
                    source_id=qa_group_id,
                    updated_at=now,
                    is_active=variant.is_active,
                )
            )
        return documents

    def _default_priority(self, source: str, fallback: int) -> int:
        return int(self.rules.source_priority.get(source, fallback))

    def _convert_simplified(self, item: dict[str, Any]) -> list[Document]:
        qa_group_id = str(item.get("id") or item.get("source_id") or item["standard_question"])
        source = str(item.get("source", "mysql_faq"))
        topic = str(item.get("category", "general"))
        default_priority = self._default_priority(source, 100)
        base_metadata = self._base_metadata(
            category=topic,
            source=source,
            priority=int(item.get("priority", default_priority)),
            language=str(item.get("language") or self.rules.default_language),
            tenant=str(item.get("tenant") or self.rules.default_tenant),
            status=int(item.get("status", 1)),
            rule_flags=item.get("rule_flags", []),
            tags=item.get("tags", []),
            qa_group_id=qa_group_id,
        )
        variants = [_QuestionVariant(content=str(item["standard_question"]), is_main=True)]
        variants.extend(
            _QuestionVariant(content=str(similar), is_main=False)
            for similar in item.get("similar_questions", [])
        )
        return self._expand_variants(
            qa_group_id=qa_group_id,
            source=source,
            topic=topic,
            answer=str(item["answer"]),
            base_metadata=base_metadata,
            variants=variants,
        )

    def _convert_legacy(self, item: dict[str, Any]) -> list[Document]:
        main_question = str(item.get("question_content", ""))
        qa_group_id = str(item.get("question_id") or item.get("id") or main_question)
        source = str(item.get("source", "mysql_knowledge"))
        topic = str(item.get("category_all_name", "general"))
        answer_items = item.get("answer_content_list", [])
        answer_text = "\n".join(
            str(answer.get("answer_content", ""))
            for answer in answer_items
            if answer.get("answer_content")
        )
        status = int(item.get("status", 1))
        main_active = status == 1 and int(item.get("is_delete", 0)) == 0
        default_priority = self._default_priority(source, 80)
        base_metadata = self._base_metadata(
            category=topic,
            source=source,
            priority=int(item.get("priority", default_priority)),
            language=str(item.get("language") or self.rules.default_language),
            tenant=str(item.get("tenant") or item.get("base_name") or self.rules.default_tenant),
            valid_from=item.get("valid_begin_time"),
            valid_to=item.get("valid_end_time"),
            status=status,
            rule_flags=item.get("rule_flags", []),
            tags=item.get("tags", []),
            qa_group_id=qa_group_id,
            extra={"answers": answer_items},
        )
        variants = [_QuestionVariant(content=main_question, is_main=True, is_active=main_active)]
        for similar in item.get("similar_question_list", []):
            variants.append(
                _QuestionVariant(
                    content=str(similar.get("similar_question", "")),
                    is_main=False,
                    is_active=int(similar.get("is_delete", 0)) == 0,
                    extra_metadata={"similar_id": similar.get("similar_id")},
                )
            )
        return self._expand_variants(
            qa_group_id=qa_group_id,
            source=source,
            topic=topic,
            answer=answer_text,
            base_metadata=base_metadata,
            variants=variants,
        )
