"""How the API hands media work to the job queue. Services depend on the MediaJobs
protocol, so they never import Celery and tests can swap in a fake.
"""

from functools import partial
from typing import Protocol

from anyio import to_thread

from app.storage.base import StoredMedia


class MediaJobs(Protocol):
    async def schedule_delete(self, media: StoredMedia) -> None:
        """Queue the file for deletion. Raises if the job couldn't be queued."""
        ...


class CeleryMediaJobs:
    async def schedule_delete(self, media: StoredMedia) -> None:
        from app.jobs.media.tasks import delete_media  # noqa: PLC0415 - keeps Celery off import

        # Publishing is a blocking socket call, so it runs off the event loop. retry=False
        # fails fast when Redis is down instead of holding the request open.
        await to_thread.run_sync(
            partial(
                delete_media.apply_async,
                args=(media.public_id, media.media_type.value),
                retry=False,
            )
        )
