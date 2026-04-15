from fastapi import APIRouter, Depends

from hybrid_qa_service.api.dependencies import get_converter
from hybrid_qa_service.api.schemas import ConvertDocumentsRequest
from hybrid_qa_service.ingestion.qa_converter import QAJsonConverter

router = APIRouter(prefix="/v1/documents", tags=["documents"])


@router.post("/convert")
def convert_documents(
    request: ConvertDocumentsRequest,
    converter: QAJsonConverter = Depends(get_converter),
) -> dict:
    documents = converter.convert_many(request.items)
    return {"status": "ok", "count": len(documents), "documents": [document.to_dict() for document in documents]}
