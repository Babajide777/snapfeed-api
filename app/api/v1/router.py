"""Aggregates every v1 resource router. New resources are included here."""

from fastapi import APIRouter

api_v1_router = APIRouter()

# Stage 2: api_v1_router.include_router(posts.router, prefix="/posts", tags=["posts"])
