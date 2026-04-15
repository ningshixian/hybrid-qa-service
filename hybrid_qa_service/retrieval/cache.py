from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from typing import Any


class LocalLRUCache:
    def __init__(self, max_size: int = 128) -> None:
        self.max_size = max_size
        self._cache: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def get(self, key: str) -> dict[str, Any] | None:
        if key not in self._cache:
            return None
        value = self._cache.pop(key)
        self._cache[key] = value
        return value

    def set(self, key: str, value: dict[str, Any]) -> None:
        if key in self._cache:
            self._cache.pop(key)
        self._cache[key] = value
        while len(self._cache) > self.max_size:
            self._cache.popitem(last=False)


class QueryCache:
    def __init__(self, redis_url: str | None = None, ttl_seconds: int = 300):
        self.redis_url = redis_url
        self.ttl_seconds = ttl_seconds
        self.local_cache = LocalLRUCache()
        self._redis_client = None

    def key_for(
        self,
        normalized_query: str,
        filters: dict[str, Any] | None,
        tenant: str,
        language: str,
    ) -> str:
        payload = json.dumps(filters or {}, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(f"{normalized_query}|{payload}|{tenant}|{language}".encode("utf-8")).hexdigest()
        return f"qa:{digest}"

    def get(self, key: str, index_version: str) -> dict[str, Any] | None:
        cached = self.local_cache.get(key)
        if cached and cached.get("index_version") == index_version:
            return cached
        client = self._redis()
        if client is None:
            return None
        raw = client.get(key)
        if not raw:
            return None
        payload = json.loads(raw)
        if payload.get("index_version") != index_version:
            return None
        self.local_cache.set(key, payload)
        return payload

    def set(self, key: str, payload: dict[str, Any]) -> None:
        self.local_cache.set(key, payload)
        client = self._redis()
        if client is not None:
            client.setex(key, self.ttl_seconds, json.dumps(payload, ensure_ascii=False))

    def _redis(self):
        if self.redis_url is None:
            return None
        if self._redis_client is not None:
            return self._redis_client
        try:
            import redis
        except Exception:
            return None
        try:
            self._redis_client = redis.from_url(self.redis_url, decode_responses=True)
            self._redis_client.ping()
        except Exception:
            self._redis_client = None
        return self._redis_client
