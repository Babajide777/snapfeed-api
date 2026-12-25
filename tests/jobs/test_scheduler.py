from typing import Any

import pytest

from app.jobs.media import tasks
from app.jobs.media.scheduler import CeleryMediaJobs
from app.storage.base import MediaType, StoredMedia

pytestmark = pytest.mark.anyio

MEDIA = StoredMedia(
    public_id="snapfeed/posts/abc",
    url="https://res.cloudinary.test/video/upload/abc.mp4",
    media_type=MediaType.VIDEO,
    format="mp4",
    bytes=10,
)


async def test_celery_media_jobs_publishes_delete_task(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(tasks.delete_media, "apply_async", lambda **kw: calls.append(kw))

    await CeleryMediaJobs().schedule_delete(MEDIA)

    assert calls == [{"args": ("snapfeed/posts/abc", "video"), "retry": False}]


async def test_celery_media_jobs_propagates_broker_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(**_kw: Any) -> None:
        raise ConnectionError("Redis is unreachable.")

    monkeypatch.setattr(tasks.delete_media, "apply_async", down)

    with pytest.raises(ConnectionError):
        await CeleryMediaJobs().schedule_delete(MEDIA)
