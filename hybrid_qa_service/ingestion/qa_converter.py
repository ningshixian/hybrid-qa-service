from __future__ import annotations

from datetime import datetime
from typing import Any

from hybrid_qa_service.core.models import Document


class QAJsonConverter:
    """将多种问答 JSON 结构统一转换为内部 Document 对象。

    支持两类输入：
    1. 简化 FAQ 结构：`standard_question/similar_questions/answer`
    2. 兼容旧项目的 legacy 结构：`question_content/similar_question_list/answer_content_list`
    """

    def convert_many(self, items: list[dict[str, Any]]) -> list[Document]:
        """批量转换多个 QA 条目。"""
        documents: list[Document] = []
        for item in items:
            documents.extend(self.convert_one(item))
        return documents

    def convert_one(self, item: dict[str, Any]) -> list[Document]:
        """自动识别输入结构并路由到对应转换逻辑。"""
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
    ) -> dict[str, Any]:
        """构造统一的 metadata 结构，方便后续过滤和规则计算。"""
        return {
            "category": category,
            "tags": tags or [],
            "tenant": tenant,
            "language": language,
            "priority": priority,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "status": status,
            "rule_flags": rule_flags or [],
            "qa_group_id": qa_group_id,
            "source": source,
        }

    def _build_document(
        self,
        *,
        doc_id: str,
        source_id: str,
        content: str,
        answer: str,
        topic: str,
        source: str,
        metadata: dict[str, Any],
        is_active: bool = True,
    ) -> Document:
        """根据规范字段构建内部 Document。"""
        return Document(
            id=doc_id,
            content=content,
            answer=answer,
            topic=topic,
            metadata=metadata,
            source=source,
            source_id=source_id,
            updated_at=datetime.utcnow(),
            is_active=is_active,
        )

    def _convert_simplified(self, item: dict[str, Any]) -> list[Document]:
        """处理简化 FAQ 结构。

        规则：
        - 标准问展开为 1 个主 Document
        - 每个相似问再展开为 1 个子 Document
        - 所有文档共享同一个 source_id / qa_group_id / answer
        """
        qa_group_id = item.get("id") or item.get("source_id") or item["standard_question"]
        source = item.get("source", "mysql_faq")
        topic = item.get("category", "general")
        metadata = self._base_metadata(
            category=topic,
            source=source,
            priority=int(item.get("priority", 100)),
            language=item.get("language", "zh"),
            tenant=item.get("tenant", "default"),
            status=int(item.get("status", 1)),
            rule_flags=item.get("rule_flags", []),
            tags=item.get("tags", []),
            qa_group_id=qa_group_id,
        )
        docs = [
            self._build_document(
                doc_id=Document.generate_id(qa_group_id, item["standard_question"]),
                source_id=qa_group_id,
                content=item["standard_question"],
                answer=item["answer"],
                topic=topic,
                source=source,
                metadata={**metadata, "is_main_question": True},
            )
        ]
        for similar_question in item.get("similar_questions", []):
            docs.append(
                self._build_document(
                    doc_id=Document.generate_id(qa_group_id, similar_question),
                    source_id=qa_group_id,
                    content=similar_question,
                    answer=item["answer"],
                    topic=topic,
                    source=source,
                    metadata={**metadata, "is_main_question": False},
                )
            )
        return docs

    def _convert_legacy(self, item: dict[str, Any]) -> list[Document]:
        """处理旧 FAQ/知识库结构，兼容已有字段命名。"""
        qa_group_id = item.get("question_id") or item.get("id") or item.get("question_content", "")
        source = item.get("source", "mysql_knowledge")
        topic = item.get("category_all_name", "general")
        answer_items = item.get("answer_content_list", [])
        # 多个答案片段合并为统一文本，便于检索结果直接返回。
        answer_text = "\n".join(answer.get("answer_content", "") for answer in answer_items if answer.get("answer_content"))
        metadata = self._base_metadata(
            category=topic,
            source=source,
            priority=int(item.get("priority", 80)),
            language=item.get("language", "zh"),
            tenant=item.get("tenant", "default"),
            valid_from=item.get("valid_begin_time"),
            valid_to=item.get("valid_end_time"),
            status=int(item.get("status", 1)),
            rule_flags=item.get("rule_flags", []),
            tags=item.get("tags", []),
            qa_group_id=qa_group_id,
        )
        docs = [
            self._build_document(
                doc_id=Document.generate_id(qa_group_id, item.get("question_content", "")),
                source_id=qa_group_id,
                content=item.get("question_content", ""),
                answer=answer_text,
                topic=topic,
                source=source,
                metadata={**metadata, "answers": answer_items, "is_main_question": True},
                is_active=int(item.get("status", 1)) == 1 and int(item.get("is_delete", 0)) == 0,
            )
        ]
        for similar in item.get("similar_question_list", []):
            content = similar.get("similar_question", "")
            if not content:
                continue
            docs.append(
                self._build_document(
                    doc_id=Document.generate_id(qa_group_id, content),
                    source_id=qa_group_id,
                    content=content,
                    answer=answer_text,
                    topic=topic,
                    source=source,
                    metadata={
                        **metadata,
                        "answers": answer_items,
                        "similar_id": similar.get("similar_id"),
                        "is_main_question": False,
                    },
                    is_active=int(similar.get("is_delete", 0)) == 0,
                )
            )
        return docs
