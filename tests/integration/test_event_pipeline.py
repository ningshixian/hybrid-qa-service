from hybrid_qa_service.core.config import get_settings
from hybrid_qa_service.core.models import Document, SearchMode
from hybrid_qa_service.db.base import Base
from hybrid_qa_service.db.session import get_postgres_engine
from hybrid_qa_service.ingestion.events import EventOperation, KnowledgeEvent
from hybrid_qa_service.ingestion.kafka_bus import InMemoryEventBus
from hybrid_qa_service.ingestion.normalizer import KnowledgeNormalizer
from hybrid_qa_service.retrieval.cache import QueryCache
from hybrid_qa_service.retrieval.service import HybridIndexRegistry, RetrievalService


def test_event_pipeline_upsert_and_delete():
    Base.metadata.create_all(bind=get_postgres_engine())
    settings = get_settings()
    bus = InMemoryEventBus()
    normalizer = KnowledgeNormalizer()
    registry = HybridIndexRegistry(settings)
    service = RetrievalService(settings, registry, QueryCache(redis_url=None))

    raw_event = KnowledgeEvent(
        doc_id="faq-777",
        operation=EventOperation.UPSERT,
        payload={
            "id": "faq-777",
            "standard_question": "如何绑定车辆？",
            "similar_questions": ["怎么绑定车机？"],
            "answer": "打开 App 后扫描二维码绑定。",
            "category": "vehicle",
            "source": "mysql_faq",
        },
        source="mysql_faq",
        source_id="faq-777",
    )
    bus.publish(settings.kafka.raw_topic, raw_event)
    for event in bus.consume(settings.kafka.raw_topic):
        for normalized in normalizer.normalize_event(event):
            bus.publish(settings.kafka.normalized_topic, normalized)
    for event in bus.consume(settings.kafka.normalized_topic):
        registry.upsert([Document.from_dict(event.payload)])
    search_payload = service.search("如何绑定车辆？", top_k=5, mode=SearchMode.HYBRID)
    assert any(result["topic"] == "vehicle" for result in search_payload["results"])

    delete_event = KnowledgeEvent(
        doc_id="faq-777",
        operation=EventOperation.DELETE,
        payload={},
        source="mysql_faq",
        source_id="faq-777",
    )
    registry.delete_by_source(delete_event.source_id)
    remaining = [document.source_id for document in registry.all_documents()]
    assert "faq-777" not in remaining
