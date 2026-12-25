"""Media storage jobs."""

import asyncio

from celery import Task

from app.core.config import get_settings
from app.core.exceptions import StorageError, StorageUnavailableError
from app.core.logging import get_logger
from app.jobs.celery_app import celery_app
from app.storage import build_media_storage
from app.storage.base import MediaType

logger = get_logger(__name__)

MAX_RETRIES = 8  # with backoff capped at 10 minutes: retries span roughly half an hour


@celery_app.task(
    bind=True,
    name="media.delete",
    autoretry_for=(StorageError,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=MAX_RETRIES,
)
def delete_media(self: Task[..., None], public_id: str, media_type: str) -> None:
    """Delete a file from media storage.

    Idempotent: storage treats an already-deleted file as success, so a redelivered or
    retried job is harmless. Provider errors are retried with exponential backoff; once
    retries run out the file is logged as orphaned for manual cleanup.
    """
    storage = build_media_storage(get_settings())
    log = logger.bind(public_id=public_id, attempt=self.request.retries + 1)
    try:
        asyncio.run(storage.delete(public_id, media_type=MediaType(media_type)))
    except StorageUnavailableError:
        # Retrying can't fix missing configuration.
        log.error("orphaned_media", reason="storage_unavailable")
        return
    except StorageError:
        if self.request.retries >= MAX_RETRIES:
            log.error("orphaned_media", reason="retries_exhausted")
        raise
    log.info("media_deleted")
