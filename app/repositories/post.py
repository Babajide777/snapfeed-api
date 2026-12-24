"""Data access for posts. Repositories flush, never commit; services own transactions."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import Cursor
from app.models.post import Post


class PostRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, post: Post) -> Post:
        self.session.add(post)
        await self.session.flush()
        await self.session.refresh(post)  # load server-generated timestamps
        return post

    async def get(self, post_id: uuid.UUID) -> Post | None:
        return await self.session.get(Post, post_id)

    async def delete(self, post: Post) -> None:
        await self.session.delete(post)
        await self.session.flush()

    async def list_newest(self, *, limit: int, before: Cursor | None = None) -> Sequence[Post]:
        stmt = select(Post).order_by(Post.created_at.desc(), Post.id.desc()).limit(limit)
        if before is not None:
            stmt = stmt.where(tuple_(Post.created_at, Post.id) < tuple_(*before))
        result = await self.session.scalars(stmt)
        return result.all()
