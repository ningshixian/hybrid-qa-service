from hybrid_qa_service.retrieval.cache import QueryCache


def test_cache_respects_index_version():
    cache = QueryCache(redis_url=None, ttl_seconds=60)
    key = cache.key_for("reset password", {"operator": "AND", "conditions": []}, "demo", "zh")
    cache.set(key, {"index_version": "v1", "value": 1})
    assert cache.get(key, "v1")["value"] == 1
    assert cache.get(key, "v2") is None
