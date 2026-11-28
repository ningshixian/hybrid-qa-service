from __future__ import annotations

from datetime import datetime
from typing import Any

from hybrid_qa_service.core.models import Document, SearchHit, ensure_utc, utc_now


def _parse_date(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    if isinstance(value, (int, float)):
        return None
    try:
        return ensure_utc(value)
    except ValueError:
        return None


def _field_value(document: Document, field: str) -> Any:
    if "." not in field:
        if hasattr(document, field):
            return getattr(document, field)
        return document.metadata.get(field)
    root, *rest = field.split(".")
    value: Any = document.metadata if root == "meta" else getattr(document, root, None)
    for part in rest:
        if isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def _compare_ordered(left_raw: Any, operator: str, right_raw: Any) -> bool:
    if left_raw is None or right_raw is None:
        return False
    left_dt = _parse_date(left_raw)
    right_dt = _parse_date(right_raw)
    if left_dt is not None and right_dt is not None:
        left, right = left_dt, right_dt
    elif left_dt is not None or right_dt is not None:
        return False
    else:
        left, right = left_raw, right_raw
    try:
        if operator == ">":
            return bool(left > right)
        if operator == ">=":
            return bool(left >= right)
        if operator == "<":
            return bool(left < right)
        return bool(left <= right)
    except TypeError:
        return False


def _compare(document_value: Any, operator: str, filter_value: Any) -> bool:
    if operator == "==":
        return bool(document_value == filter_value)
    if operator == "!=":
        return bool(document_value != filter_value)
    if operator == "in":
        return document_value in filter_value if isinstance(filter_value, list) else False
    if operator == "not in":
        return document_value not in filter_value if isinstance(filter_value, list) else True
    if operator in {">", ">=", "<", "<="}:
        return _compare_ordered(document_value, operator, filter_value)
    raise ValueError(f"Unsupported operator: {operator}")


def matches_filter(hit: SearchHit, filters: dict[str, Any]) -> bool:
    if "field" in filters:
        value = _field_value(hit.document, filters["field"])
        return _compare(value, filters["operator"], filters["value"])
    operator = str(filters.get("operator", "AND")).upper()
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
    now = utc_now()
    valid_hits: list[SearchHit] = []
    for hit in hits:
        if not hit.document.is_active:
            continue
        if hit.document.metadata.get("status", 1) != 1:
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
    boosted: list[SearchHit] = []
    for hit in hits:
        priority = int(hit.document.metadata.get("priority", 0))
        source_boost = int(source_priority.get(hit.document.source, 0))
        boosted.append(hit.copy_with(fused_score=hit.fused_score + (priority + source_boost) / 1000.0))
    return sorted(boosted, key=lambda item: item.fused_score, reverse=True)
