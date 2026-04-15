from hybrid_qa_service.api.routes.admin import router as admin_router
from hybrid_qa_service.api.routes.documents import router as documents_router
from hybrid_qa_service.api.routes.health import router as health_router
from hybrid_qa_service.api.routes.search import router as search_router

__all__ = ["admin_router", "documents_router", "health_router", "search_router"]
