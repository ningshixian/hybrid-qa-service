from hybrid_qa_service.core.models import Document, SearchHit
from hybrid_qa_service.retrieval.filters import pre_filter, priority_rule_filter, validity_filter


def _hit(document: Document, score: float = 1.0) -> SearchHit:
    return SearchHit(document=document, fused_score=score)


def test_pre_filter_with_logic_dsl():
    docs = [
        _hit(Document(id="1", content="A", answer="B", topic="x", metadata={"category": "account", "tenant": "demo"})),
        _hit(Document(id="2", content="C", answer="D", topic="y", metadata={"category": "vehicle", "tenant": "demo"})),
    ]
    filters = {
        "operator": "AND",
        "conditions": [
            {"field": "meta.category", "operator": "==", "value": "account"},
            {"field": "meta.tenant", "operator": "==", "value": "demo"},
        ],
    }
    filtered = pre_filter(docs, filters)
    assert [hit.document.id for hit in filtered] == ["1"]


def test_validity_and_priority_filters():
    docs = [
        _hit(
            Document(
                id="1",
                content="A",
                answer="B",
                topic="x",
                source="mysql_faq",
                metadata={"status": 1, "priority": 100},
            ),
            score=0.5,
        ),
        _hit(
            Document(
                id="2",
                content="C",
                answer="D",
                topic="y",
                source="manual",
                metadata={"status": 0, "priority": 999},
            ),
            score=1.0,
        ),
    ]
    valid = validity_filter(docs)
    ranked = priority_rule_filter(valid, {"mysql_faq": 100})
    assert len(ranked) == 1
    assert ranked[0].document.id == "1"
    assert ranked[0].fused_score > 0.5
