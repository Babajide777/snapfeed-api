"""Business logic for posts."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.core.pagination import decode_cursor, encode_cursor
from app.jobs.media.scheduler import MediaJobs
from app.models.post import Post
from app.models.user import User
from app.policies import posts as post_policy
from app.repositories.post import PostRepository
from app.schemas.post import PostCreate
from app.services.media import validate_upload
from app.storage.base import MediaStorage, StoredMedia

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class PostPage:
    items: Sequence[Post]
    next_cursor: str | None


class PostService:
    def __init__(
        self,
        session: AsyncSession,
        storage: MediaStorage,
        jobs: MediaJobs,
        settings: Settings,
    ) -> None:
        self.session = session
        self.storage = storage
        self.jobs = jobs
        self.settings = settings
        self.posts = PostRepository(session)

    async def create_post(
        self, data: PostCreate, *, owner: User, file: BinaryIO, filename: str
    ) -> Post:
        detected = validate_upload(file, self.settings)
        media = await self.storage.upload(file, filename=filename, media_type=detected.media_type)
        try:
            post = await self.posts.add(_post_from(data, media, owner=owner))
            await self.session.commit()
        except Exception:
            # The file is stored but the post isn't: queue the orphan's removal, then re-raise.
            await self.session.rollback()
            await self._schedule_media_delete(media)
            raise
        return post

    async def get_post(self, post_id: uuid.UUID) -> Post:
        post = await self.posts.get(post_id)
        if post is None:
            raise NotFoundError("Post not found.", details={"post_id": str(post_id)})
        return post

    async def delete_post(self, post_id: uuid.UUID, *, actor: User) -> None:
        """Delete the row, commit, then queue the file's deletion as a background job.

        Only the post's owner may delete it (403 otherwise). The job is queued only after
        the commit, so it never runs for a delete that was rolled back, and no post can
        point at missing media. The job retries on its own.
        """
        post = await self.get_post(post_id)
        post_policy.ensure_can_delete(actor, post)
        media = StoredMedia(
            public_id=post.media_public_id,
            url=post.media_url,
            media_type=post.media_type,
            format=post.media_format,
            bytes=post.media_bytes,
        )
        await self.posts.delete(post)
        await self.session.commit()
        await self._schedule_media_delete(media)

    async def list_posts(self, *, limit: int, cursor: str | None = None) -> PostPage:
        before = decode_cursor(cursor) if cursor else None
        # Fetch one extra row to learn whether another page exists without a COUNT query.
        rows = await self.posts.list_newest(limit=limit + 1, before=before)
        items, has_more = rows[:limit], len(rows) > limit
        next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if has_more else None
        return PostPage(items=items, next_cursor=next_cursor)

    async def _schedule_media_delete(self, media: StoredMedia) -> None:
        try:
            await self.jobs.schedule_delete(media)
        except Exception:
            # Never fail the request (or mask an original error) over cleanup. The log
            # line is the record for manual cleanup.
            logger.exception("orphaned_media", public_id=media.public_id, reason="enqueue_failed")


def _post_from(data: PostCreate, media: StoredMedia, *, owner: User) -> Post:
    return Post(
        owner=owner,
        caption=data.caption,
        media_public_id=media.public_id,
        media_url=media.url,
        media_type=media.media_type,
        media_format=media.format,
        media_bytes=media.bytes,
        media_width=media.width,
        media_height=media.height,
        media_duration_seconds=media.duration_seconds,
    )
