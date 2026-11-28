from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hybrid_qa_service.api.routes import admin_router, documents_router, health_router, search_router
from hybrid_qa_service.runtime import ServiceContainer, get_container


def create_app(container: ServiceContainer | None = None) -> FastAPI:
    active_container = container or get_container()
    app = FastAPI(
        title=active_container.settings.app.name,
        version=active_container.settings.app.version,
    )
    app.state.container = active_container
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_container.settings.api.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(search_router)
    app.include_router(documents_router)
    app.include_router(admin_router)
    return app
