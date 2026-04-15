from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from hybrid_qa_service.core.models import SearchHit


def _parse_date(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _field_value(document, field: str):
    if "." not in field:
        if hasattr(document, field):
            return getattr(document, field)
        return document.metadata.get(field)
    root, *rest = field.split(".")
    if root == "meta":
        value = document.metadata
    else:
        value = getattr(document, root, None)
    for part in rest:
        if isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def _compare(document_value: Any, operator: str, filter_value: Any) -> bool:
    if operator == "==":
        return document_value == filter_value
    if operator == "!=":
        return document_value != filter_value
    if operator == "in":
        return document_value in filter_value if isinstance(filter_value, list) else False
    if operator == "not in":
        return document_value not in filter_value if isinstance(filter_value, list) else True
    if operator in {">", ">=", "<", "<="}:
        left = _parse_date(document_value) or document_value
        right = _parse_date(filter_value) or filter_value
        if operator == ">":
            return left > right
        if operator == ">=":
            return left >= right
        if operator == "<":
            return left < right
        return left <= right
    raise ValueError(f"Unsupported operator: {operator}")


def matches_filter(hit: SearchHit, filters: dict[str, Any]) -> bool:
    if "field" in filters:
        value = _field_value(hit.document, filters["field"])
        return _compare(value, filters["operator"], filters["value"])
    operator = filters.get("operator", "AND").upper()
    conditions = filters.get("conditions", [])
    if operator == "AND":
        return all(matches_filter(hit, condition) for condition in conditions)
    if operator == "OR":
        return any(matches_filter(hit, condition) for condition in conditions)
    if operator == "NOT":
        return not all(matches_filter(hit, condition) for condition in conditions)
    raise ValueError(f"Unsupported logical operator: {operator}")


def pre_filter(hits: list[SearchHit], filters: dict[str, Any] | None) -> list[SearchHit]:
    if not filters:
        return hits
    return [hit for hit in hits if matches_filter(hit, filters)]


def validity_filter(hits: list[SearchHit]) -> list[SearchHit]:
    now = datetime.now(timezone.utc)
    valid_hits: list[SearchHit] = []
    for hit in hits:
        if not hit.document.is_active:
            continue
        status = hit.document.metadata.get("status", 1)
        if status != 1:
            continue
        valid_from = _parse_date(hit.document.metadata.get("valid_from"))
        valid_to = _parse_date(hit.document.metadata.get("valid_to"))
        if valid_from and valid_from > now:
            continue
        if valid_to and valid_to < now:
            continue
        valid_hits.append(hit)
    return valid_hits


def priority_rule_filter(hits: list[SearchHit], source_priority: dict[str, int]) -> list[SearchHit]:
    for hit in hits:
        priority = int(hit.document.metadata.get("priority", 0))
        source_boost = int(source_priority.get(hit.document.source, 0))
        hit.fused_score += (priority + source_boost) / 1000.0
    return sorted(hits, key=lambda item: item.fused_score, reverse=True)
