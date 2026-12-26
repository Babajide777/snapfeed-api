import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from app.core.config import Settings
from app.core.exceptions import NotFoundError, PermissionDeniedError, StorageError
from app.models.post import Post
from app.models.user import User
from app.schemas.post import PostCreate
from app.services.post import PostService
from app.storage.base import MediaType
from tests import factories as f
from tests.fakes import InMemoryMediaJobs, InMemoryMediaStorage

pytestmark = pytest.mark.anyio


@pytest.fixture
async def owner(db_session: AsyncSession) -> User:
    user = f.build_user(display_name="Owner")
    db_session.add(user)
    await db_session.flush()
    return user


@pytest.fixture
def service(
    db_session: AsyncSession,
    media_storage: InMemoryMediaStorage,
    media_jobs: InMemoryMediaJobs,
    settings: Settings,
) -> PostService:
    return PostService(db_session, media_storage, media_jobs, settings)


async def test_create_post_uploads_then_persists(
    owner: User, service: PostService, media_storage: InMemoryMediaStorage
) -> None:
    post = await service.create_post(
        PostCreate(caption="  Hello Bradford  "),
        owner=owner,
        file=io.BytesIO(f.MP4),
        filename="clip.mp4",
    )

    assert post.caption == "Hello Bradford"
    assert post.media_type is MediaType.VIDEO
    assert post.media_public_id in media_storage.files
    assert post.created_at.tzinfo is not None
    assert (await service.get_post(post.id)).id == post.id


async def test_create_post_stores_blank_caption_as_null(owner: User, service: PostService) -> None:
    post = await service.create_post(
        PostCreate(caption="   "), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
    )

    assert post.caption is None


async def test_failed_upload_writes_nothing(
    owner: User, service: PostService, media_storage: InMemoryMediaStorage, db_session: AsyncSession
) -> None:
    media_storage.fail_uploads = True

    with pytest.raises(StorageError):
        await service.create_post(
            PostCreate(), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
        )

    assert (await db_session.scalars(select(Post))).all() == []


async def test_failed_insert_queues_deletion_of_the_uploaded_file(
    owner: User, service: PostService, media_jobs: InMemoryMediaJobs, db_session: AsyncSession
) -> None:
    existing = f.build_post(media_public_id="snapfeed/posts/test-1")
    db_session.add(existing)
    await db_session.flush()

    # The fake hands out "snapfeed/posts/test-1" first, so the insert hits the unique key.
    with pytest.raises(Exception, match="uq_posts_media_public_id"):
        await service.create_post(
            PostCreate(), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
        )

    assert media_jobs.scheduled_deletes == ["snapfeed/posts/test-1"]


async def test_failed_insert_survives_a_failing_enqueue(
    owner: User, service: PostService, media_jobs: InMemoryMediaJobs, db_session: AsyncSession
) -> None:
    db_session.add(f.build_post(media_public_id="snapfeed/posts/test-1"))
    await db_session.flush()
    media_jobs.fail = True

    # The original database error still surfaces, not the enqueue failure.
    with pytest.raises(Exception, match="uq_posts_media_public_id"):
        await service.create_post(
            PostCreate(), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
        )


async def test_get_post_raises_not_found(service: PostService) -> None:
    with pytest.raises(NotFoundError):
        await service.get_post(uuid.uuid4())


async def test_list_posts_pages_through_everything_once(
    service: PostService, db_session: AsyncSession
) -> None:
    posts = [f.build_post() for _ in range(5)]
    db_session.add_all(posts)
    await db_session.flush()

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
    assert set(seen) == {p.id for p in posts}


async def test_list_posts_empty(service: PostService) -> None:
    page = await service.list_posts(limit=10)

    assert list(page.items) == []
    assert page.next_cursor is None


async def test_list_posts_returns_newest_first(
    service: PostService, db_session: AsyncSession
) -> None:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    for days in (0, 2, 1):
        db_session.add(f.build_post(caption=f"day {days}", created_at=base + timedelta(days=days)))
    await db_session.flush()

    page = await service.list_posts(limit=10)

    assert [p.caption for p in page.items] == ["day 2", "day 1", "day 0"]


async def test_delete_post_removes_row_then_queues_media_delete(
    owner: User,
    service: PostService,
    media_storage: InMemoryMediaStorage,
    media_jobs: InMemoryMediaJobs,
) -> None:
    post = await service.create_post(
        PostCreate(), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
    )

    await service.delete_post(post.id, actor=owner)

    with pytest.raises(NotFoundError):
        await service.get_post(post.id)
    assert media_jobs.scheduled_deletes == [post.media_public_id]
    assert media_storage.deleted == []  # the worker does the deleting, not the request


async def test_delete_post_succeeds_and_logs_orphan_if_enqueue_fails(
    owner: User, service: PostService, media_jobs: InMemoryMediaJobs
) -> None:
    post = await service.create_post(
        PostCreate(), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
    )
    media_jobs.fail = True

    with capture_logs() as logs:
        await service.delete_post(post.id, actor=owner)

    with pytest.raises(NotFoundError):
        await service.get_post(post.id)
    orphan = next(e for e in logs if e["event"] == "orphaned_media")
    assert orphan["public_id"] == post.media_public_id
    assert orphan["reason"] == "enqueue_failed"


async def test_delete_missing_post_raises_not_found(service: PostService, owner: User) -> None:
    with pytest.raises(NotFoundError):
        await service.delete_post(uuid.uuid4(), actor=owner)


async def test_only_the_owner_can_delete(
    service: PostService,
    owner: User,
    media_jobs: InMemoryMediaJobs,
    db_session: AsyncSession,
) -> None:
    post = await service.create_post(
        PostCreate(), owner=owner, file=io.BytesIO(f.PNG), filename="a.png"
    )
    intruder = f.build_user(display_name="Intruder")
    db_session.add(intruder)
    await db_session.flush()

    with capture_logs() as logs, pytest.raises(PermissionDeniedError):
        await service.delete_post(post.id, actor=intruder)

    assert (await service.get_post(post.id)).id == post.id  # still there
    assert media_jobs.scheduled_deletes == []  # and its file untouched
    denied = next(e for e in logs if e["event"] == "post_delete_forbidden")
    assert denied["actor_id"] == str(intruder.id)
