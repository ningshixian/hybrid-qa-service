from pydantic import BaseModel, Field


class BaseResponse(BaseModel):
    status: str = Field(default="ok")
