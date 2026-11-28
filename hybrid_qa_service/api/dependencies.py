from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter
from hybrid_qa_service.retrieval.service import RetrievalService
from hybrid_qa_service.runtime import ServiceContainer, get_container


def get_app_container(request: Request) -> ServiceContainer:
    """Resolve the active ServiceContainer from app state or process default."""
    container = getattr(request.app.state, "container", None)
    if container is not None:
        return container
    return get_container()


def get_retrieval_service(
    container: Annotated[ServiceContainer, Depends(get_app_container)],
) -> RetrievalService:
    """Provide RetrievalService via FastAPI dependency injection."""
    return container.retrieval_service


def get_converter(
    container: Annotated[ServiceContainer, Depends(get_app_container)],
) -> QAJsonConverter:
    """Provide QAJsonConverter via FastAPI dependency injection."""
    return container.converter
