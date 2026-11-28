from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hybrid_qa_service.api.dependencies import get_retrieval_service
from hybrid_qa_service.api.schemas import SearchRequest, SearchResponse, SimilarityRequest, SimilarityResponse
from hybrid_qa_service.core.models import SearchMode
from hybrid_qa_service.retrieval.service import RetrievalService

router = APIRouter(prefix="/v1", tags=["search"])


@router.post("/search", response_model=SearchResponse)
def search(
    request: SearchRequest,
    service: Annotated[RetrievalService, Depends(get_retrieval_service)],
) -> SearchResponse:
    payload = service.search(
        query=request.query,
        top_k=request.top_k,
        mode=SearchMode(request.mode),
        filters=request.filters,
        use_cache=request.use_cache,
        use_rerank=request.use_rerank,
        debug=request.debug,
    )
    return SearchResponse.model_validate(payload)


@router.post("/search/similarity", response_model=SimilarityResponse)
def similarity(
    request: SimilarityRequest,
    service: Annotated[RetrievalService, Depends(get_retrieval_service)],
) -> SimilarityResponse:
    payload = service.similarity(request.query, request.top_k)
    return SimilarityResponse.model_validate(payload)
