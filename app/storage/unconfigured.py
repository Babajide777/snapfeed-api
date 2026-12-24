from typing import BinaryIO, NoReturn

from app.core.exceptions import StorageUnavailableError
from app.storage.base import MediaType


class UnconfiguredStorage:
    """Stand-in when no provider is configured: the app boots, uploads answer 503."""

    def _unavailable(self) -> NoReturn:
        raise StorageUnavailableError("Media storage is not configured.")

    async def upload(self, file: BinaryIO, *, filename: str, media_type: MediaType) -> NoReturn:
        self._unavailable()

    async def delete(self, public_id: str, *, media_type: MediaType) -> NoReturn:
        self._unavailable()
