from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from hybrid_qa_service.api.routes import admin_router, documents_router, health_router, search_router
from hybrid_qa_service.core.config import get_settings
from hybrid_qa_service.runtime import ServiceContainer, get_container


def create_app(container: ServiceContainer | None = None) -> FastAPI:
    settings = container.settings if container is not None else get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_container = container is None
        active = container if container is not None else get_container()
        app.state.container = active
        try:
            yield
        finally:
            if owns_container:
                active.close()

    app = FastAPI(
        title=settings.app.name,
        version=settings.app.version,
        lifespan=lifespan,
    )
    if container is not None:
        app.state.container = container
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(search_router)
    app.include_router(documents_router)
    app.include_router(admin_router)
    return app
