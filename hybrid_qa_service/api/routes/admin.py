import json

from fastapi import APIRouter, Depends

from hybrid_qa_service.api.dependencies import get_container
from hybrid_qa_service.api.schemas import RebuildRequest

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.post("/rebuild")
def rebuild_index(
    request: RebuildRequest,
    container=Depends(get_container),
) -> dict:
    if request.items is not None:
        documents = container.converter.convert_many(request.items)
    else:
        data_path = container.settings.resolve_path(container.settings.app.data_path)
        payload = json.loads(data_path.read_text(encoding="utf-8"))
        documents = container.converter.convert_many(payload)
    return container.retrieval_service.rebuild(documents)


@router.get("/index/status")
def index_status(container=Depends(get_container)) -> dict:
    return {"status": "ok", "data": container.registry.status()}
