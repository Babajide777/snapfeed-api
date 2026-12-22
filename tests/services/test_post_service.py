import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.post import Post
from app.schemas.post import PostCreate
from app.services.post import PostService

pytestmark = pytest.mark.anyio


async def test_create_post_persists_and_sets_timestamps(db_session: AsyncSession) -> None:
    service = PostService(db_session)

    post = await service.create_post(PostCreate(caption="  Hello Bradford  "))

    assert post.caption == "Hello Bradford"
    assert post.created_at is not None
    assert post.created_at.tzinfo is not None
    assert (await service.get_post(post.id)).id == post.id


async def test_get_post_raises_not_found(db_session: AsyncSession) -> None:
    with pytest.raises(NotFoundError):
        await PostService(db_session).get_post(uuid.uuid4())


async def test_list_posts_pages_through_everything_once(db_session: AsyncSession) -> None:
    service = PostService(db_session)
    created = {(await service.create_post(PostCreate(caption=f"post {i}"))).id for i in range(5)}

    seen: list[uuid.UUID] = []
    cursor: str | None = None
    pages = 0
    while True:
        page = await service.list_posts(limit=2, cursor=cursor)
        seen.extend(p.id for p in page.items)
        pages += 1
        cursor = page.next_cursor
        if cursor is None:
            break

    assert pages == 3
    assert len(seen) == len(set(seen)) == 5
    assert set(seen) == created


async def test_list_posts_empty(db_session: AsyncSession) -> None:
    page = await PostService(db_session).list_posts(limit=10)

    assert list(page.items) == []
    assert page.next_cursor is None


async def test_list_posts_returns_newest_first(db_session: AsyncSession) -> None:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for days in (0, 2, 1):
        db_session.add(Post(caption=f"day {days}", created_at=base + timedelta(days=days)))
    await db_session.flush()

    page = await PostService(db_session).list_posts(limit=10)

    assert [p.caption for p in page.items] == ["day 2", "day 1", "day 0"]
