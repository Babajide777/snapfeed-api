"""The error envelope every non-2xx response uses, as documented in OpenAPI."""

from typing import Any

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str = Field(description="Stable, machine-readable error code.", examples=["not_found"])
    message: str = Field(description="Human-readable summary.", examples=["Post not found."])
    request_id: str | None = Field(
        description="Matches the X-Request-ID response header and the server logs.",
        examples=["3f2c9a1e8b7d4c6f9e0a1b2c3d4e5f60"],
    )
    details: Any | None = Field(
        default=None,
        description="Extra context. For validation errors, a list of {loc, msg, type}.",
    )


class ErrorResponse(BaseModel):
    error: ErrorBody
