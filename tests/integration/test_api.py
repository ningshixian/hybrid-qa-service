from fastapi.testclient import TestClient

from hybrid_qa_service.main import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_search_and_similarity_endpoints():
    response = client.post("/v1/search", json={"query": "如何重置密码？", "top_k": 3, "mode": "hybrid"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["results"]
    similarity = client.post("/v1/search/similarity", json={"query": "车辆 OTA 如何升级？", "top_k": 2})
    assert similarity.status_code == 200
    assert similarity.json()["results"]


def test_convert_and_admin_status_endpoints():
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
    status = client.get("/v1/admin/index/status")
    assert status.status_code == 200
    assert "data" in status.json()
