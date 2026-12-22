"""Import every model here so Base.metadata (and Alembic autogenerate) sees it."""

from app.models.post import Post

__all__ = ["Post"]
