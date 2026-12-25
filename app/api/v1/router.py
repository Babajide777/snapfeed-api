"""Aggregates every v1 resource router. New resources are included here."""

from fastapi import APIRouter, status

from app.api.responses import error_responses
from app.api.v1.routes import auth, posts, users

# Every v1 route can return these; documenting 422 here also replaces FastAPI's
# default {"detail": [...]} schema, which our handlers never send.
api_v1_router = APIRouter(
    responses=error_responses(
        status.HTTP_422_UNPROCESSABLE_CONTENT, status.HTTP_500_INTERNAL_SERVER_ERROR
    )
)
api_v1_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_v1_router.include_router(users.router, prefix="/users", tags=["users"])
api_v1_router.include_router(posts.router, prefix="/posts", tags=["posts"])
