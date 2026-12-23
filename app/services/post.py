"""Business logic for posts."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.pagination import decode_cursor, encode_cursor
from app.models.post import Post
from app.repositories.post import PostRepository
from app.schemas.post import PostCreate


@dataclass(frozen=True, slots=True)
class PostPage:
    items: Sequence[Post]
    next_cursor: str | None


class PostService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.posts = PostRepository(session)

    async def create_post(self, data: PostCreate) -> Post:
        post = await self.posts.add(Post(caption=data.caption))
        await self.session.commit()
        return post

    async def get_post(self, post_id: uuid.UUID) -> Post:
        post = await self.posts.get(post_id)
        if post is None:
            raise NotFoundError("Post not found.", details={"post_id": str(post_id)})
        return post

    async def list_posts(self, *, limit: int, cursor: str | None = None) -> PostPage:
        before = decode_cursor(cursor) if cursor else None
        # Fetch one extra row to learn whether another page exists without a COUNT query.
        rows = await self.posts.list_newest(limit=limit + 1, before=before)
        items, has_more = rows[:limit], len(rows) > limit
        next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if has_more else None
        return PostPage(items=items, next_cursor=next_cursor)
