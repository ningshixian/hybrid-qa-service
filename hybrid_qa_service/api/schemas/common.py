from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(default="ok")
    service: str
    version: str
    index_version: str


class IndexStatusData(BaseModel):
    index_version: str
    document_count: int
    manifest_path: str


class IndexStatusResponse(BaseModel):
    status: str = Field(default="ok")
    data: IndexStatusData


class RebuildResponse(BaseModel):
    status: str = Field(default="ok")
    index_version: str
    document_count: int


class ConvertDocumentsResponse(BaseModel):
    status: str = Field(default="ok")
    count: int
    documents: list[dict[str, Any]]
