from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hybrid_qa_service.api.dependencies import get_container
from hybrid_qa_service.api.routes import admin_router, documents_router, health_router, search_router


def create_app() -> FastAPI:
    container = get_container()
    app = FastAPI(title=container.settings.app.name, version=container.settings.app.version)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=container.settings.api.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(search_router)
    app.include_router(documents_router)
    app.include_router(admin_router)
    return app
