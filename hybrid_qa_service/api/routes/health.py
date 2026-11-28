from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hybrid_qa_service.api.dependencies import get_app_container
from hybrid_qa_service.api.schemas import HealthResponse
from hybrid_qa_service.runtime import ServiceContainer

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(
    container: Annotated[ServiceContainer, Depends(get_app_container)],
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=container.settings.app.name,
        version=container.settings.app.version,
        index_version=container.registry.current_version,
    )
