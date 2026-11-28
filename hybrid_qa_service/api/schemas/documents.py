from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ConvertDocumentsRequest(BaseModel):
    items: list[dict[str, Any]]


class ConvertDocumentsResponse(BaseModel):
    status: str = Field(default="ok")
    count: int
    documents: list[dict[str, Any]]
