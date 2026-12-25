"""Provider-neutral media storage contract. Services depend on this, never on a vendor SDK."""

from dataclasses import dataclass
from enum import StrEnum
from typing import BinaryIO, Protocol


class MediaType(StrEnum):
    IMAGE = "image"
    VIDEO = "video"


@dataclass(frozen=True, slots=True)
class StoredMedia:
    public_id: str
    url: str
    media_type: MediaType
    format: str
    bytes: int
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None


class MediaStorage(Protocol):
    async def upload(self, file: BinaryIO, *, filename: str, media_type: MediaType) -> StoredMedia:
        """Store the file and return where it lives. Raises StorageError on failure."""
        ...

    async def delete(self, public_id: str, *, media_type: MediaType) -> None:
        """Remove the file. Idempotent: deleting a missing file isn't an error."""
        ...
