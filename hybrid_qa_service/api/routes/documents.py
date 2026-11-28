from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hybrid_qa_service.api.dependencies import get_converter
from hybrid_qa_service.api.schemas import ConvertDocumentsRequest, ConvertDocumentsResponse
from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter

router = APIRouter(prefix="/v1/documents", tags=["documents"])


@router.post("/convert", response_model=ConvertDocumentsResponse)
def convert_documents(
    request: ConvertDocumentsRequest,
    converter: Annotated[QAJsonConverter, Depends(get_converter)],
) -> ConvertDocumentsResponse:
    documents = converter.convert_many(request.items)
    return ConvertDocumentsResponse(
        status="ok",
        count=len(documents),
        documents=[document.to_dict() for document in documents],
    )
