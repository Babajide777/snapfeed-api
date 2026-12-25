"""Test doubles for external services."""

from dataclasses import dataclass, field
from typing import BinaryIO

from app.core.exceptions import StorageError
from app.storage.base import MediaType, StoredMedia


@dataclass
class InMemoryMediaStorage:
    """Records uploads and deletes; can be told to fail to exercise error paths."""

    files: dict[str, StoredMedia] = field(default_factory=dict)
    deleted: list[str] = field(default_factory=list)
    fail_uploads: bool = False
    fail_deletes: bool = False

    async def upload(self, file: BinaryIO, *, filename: str, media_type: MediaType) -> StoredMedia:
        if self.fail_uploads:
            raise StorageError("Media upload failed.")
        data = file.read()
        public_id = f"snapfeed/posts/test-{len(self.files) + 1}"
        ext = "mp4" if media_type is MediaType.VIDEO else "png"
        media = StoredMedia(
            public_id=public_id,
            url=f"https://res.cloudinary.test/{media_type.value}/upload/{public_id}.{ext}",
            media_type=media_type,
            format=ext,
            bytes=len(data),
            width=1,
            height=1,
            duration_seconds=1.5 if media_type is MediaType.VIDEO else None,
        )
        self.files[public_id] = media
        return media

    async def delete(self, public_id: str, *, media_type: MediaType) -> None:
        if self.fail_deletes:
            raise StorageError("Media deletion failed.")
        self.files.pop(public_id, None)
        self.deleted.append(public_id)


@dataclass
class InMemoryMediaJobs:
    """Records queued jobs instead of sending them to Redis."""

    scheduled_deletes: list[str] = field(default_factory=list)
    fail: bool = False

    async def schedule_delete(self, media: StoredMedia) -> None:
        if self.fail:
            raise ConnectionError("Redis is unreachable.")
        self.scheduled_deletes.append(media.public_id)
