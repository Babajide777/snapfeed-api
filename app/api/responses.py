"""Reusable OpenAPI `responses=` entries so every documented error uses ErrorResponse."""

from typing import Any

from fastapi import status

from app.schemas.error import ErrorResponse

_DESCRIPTIONS: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "Bad request",
    status.HTTP_401_UNAUTHORIZED: "Not authenticated",
    status.HTTP_403_FORBIDDEN: "Not allowed",
    status.HTTP_404_NOT_FOUND: "Not found",
    status.HTTP_409_CONFLICT: "Conflict",
    status.HTTP_413_CONTENT_TOO_LARGE: "Payload too large",
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: "Unsupported media type",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "Validation error",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "Unexpected server error",
    status.HTTP_502_BAD_GATEWAY: "Media storage failed",
    status.HTTP_503_SERVICE_UNAVAILABLE: "Media storage not configured",
}


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    return {
        code: {"model": ErrorResponse, "description": _DESCRIPTIONS[code]} for code in status_codes
    }
