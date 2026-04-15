from fastapi import APIRouter, Depends

from hybrid_qa_service.api.dependencies import get_retrieval_service
from hybrid_qa_service.api.schemas import SearchRequest, SimilarityRequest
from hybrid_qa_service.core.models import SearchMode
from hybrid_qa_service.retrieval.service import RetrievalService

router = APIRouter(prefix="/v1", tags=["search"])


@router.post("/search")
def search(
    request: SearchRequest,
    service: RetrievalService = Depends(get_retrieval_service),
) -> dict:
    return service.search(
        query=request.query,
        top_k=request.top_k,
        mode=SearchMode(request.mode),
        filters=request.filters,
        use_cache=request.use_cache,
        use_rerank=request.use_rerank,
        debug=request.debug,
    )


@router.post("/search/similarity")
def similarity(
    request: SimilarityRequest,
    service: RetrievalService = Depends(get_retrieval_service),
) -> dict:
    return service.similarity(request.query, request.top_k)
