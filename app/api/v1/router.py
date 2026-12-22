"""Aggregates every v1 resource router. New resources are included here."""

from fastapi import APIRouter

from app.api.v1.routes import posts

api_v1_router = APIRouter()
api_v1_router.include_router(posts.router, prefix="/posts", tags=["posts"])
