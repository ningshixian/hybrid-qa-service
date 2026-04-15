from fastapi import APIRouter

from hybrid_qa_service.api.dependencies import get_container

router = APIRouter()


@router.get("/health")
def health() -> dict:
    container = get_container()
    return {
        "status": "ok",
        "service": container.settings.app.name,
        "version": container.settings.app.version,
        "index_version": container.registry.current_version,
    }
