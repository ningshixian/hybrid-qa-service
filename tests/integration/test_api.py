from __future__ import annotations

from fastapi.testclient import TestClient

from hybrid_qa_service.main import app


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


def test_search_cache_and_similarity_endpoints() -> None:
    with TestClient(app) as client:
        first = client.post(
            "/v1/search",
            json={"query": "如何重置密码？", "top_k": 3, "mode": "hybrid", "use_cache": True, "debug": True},
        )
        assert first.status_code == 200
        first_payload = first.json()
        assert first_payload["results"]
        assert first_payload["cache_hit"] is False
        assert first_payload["results"][0]["debug"] is not None

        second = client.post(
            "/v1/search",
            json={"query": "如何重置密码？", "top_k": 3, "mode": "hybrid", "use_cache": True, "debug": True},
        )
        assert second.status_code == 200
        assert second.json()["cache_hit"] is True

        similarity = client.post("/v1/search/similarity", json={"query": "车辆 OTA 如何升级？", "top_k": 2})
        assert similarity.status_code == 200
        assert similarity.json()["results"]


def test_convert_rebuild_and_admin_status_endpoints() -> None:
    with TestClient(app) as client:
        convert = client.post(
            "/v1/documents/convert",
            json={
                "items": [
                    {
                        "id": "faq-900",
                        "standard_question": "充电口打不开怎么办？",
                        "similar_questions": ["充电口无法开启"],
                        "answer": "检查车辆是否解锁。",
                        "category": "vehicle",
                    }
                ]
            },
        )
        assert convert.status_code == 200
        assert convert.json()["count"] == 2

        rebuild = client.post("/v1/admin/rebuild", json={})
        assert rebuild.status_code == 200
        assert rebuild.json()["status"] == "ok"
        assert rebuild.json()["document_count"] >= 1

        status = client.get("/v1/admin/index/status")
        assert status.status_code == 200
        assert "data" in status.json()
