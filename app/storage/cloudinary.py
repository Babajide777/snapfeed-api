"""Cloudinary adapter. The official SDK is synchronous, so calls run in a worker thread
to keep the event loop free. Credentials are passed per call; there is no global config.
"""

from typing import Any, BinaryIO

import cloudinary.exceptions
import cloudinary.uploader
from anyio import to_thread

from app.core.config import Settings
from app.core.exceptions import StorageError
from app.core.logging import get_logger
from app.storage.base import MediaType, StoredMedia

logger = get_logger(__name__)


class CloudinaryStorage:
    def __init__(self, settings: Settings) -> None:
        if not settings.cloudinary_configured:
            raise ValueError("Cloudinary credentials are not configured.")
        assert settings.cloudinary_api_secret is not None  # noqa: S101 - narrowed above
        self._folder = settings.cloudinary_folder
        self._options: dict[str, Any] = {
            "cloud_name": settings.cloudinary_cloud_name,
            "api_key": settings.cloudinary_api_key,
            "api_secret": settings.cloudinary_api_secret.get_secret_value(),
            "secure": True,
            "timeout": settings.cloudinary_timeout_seconds,
        }

    async def upload(self, file: BinaryIO, *, filename: str, media_type: MediaType) -> StoredMedia:
        def _upload() -> dict[str, Any]:
            result: dict[str, Any] = cloudinary.uploader.upload(
                file,
                resource_type=media_type.value,
                folder=self._folder,
                filename=filename,
                use_filename=False,
                unique_filename=True,
                overwrite=False,
                **self._options,
            )
            return result

        try:
            result = await to_thread.run_sync(_upload)
        except cloudinary.exceptions.Error as exc:
            logger.warning("cloudinary_upload_failed", error=str(exc), media_type=media_type)
            raise StorageError("Media upload failed.") from exc

        duration = result.get("duration")
        return StoredMedia(
            public_id=result["public_id"],
            url=result["secure_url"],
            media_type=media_type,
            format=result["format"],
            bytes=result["bytes"],
            width=result.get("width"),
            height=result.get("height"),
            duration_seconds=float(duration) if duration is not None else None,
        )

    async def delete(self, public_id: str, *, media_type: MediaType) -> None:
        def _destroy() -> dict[str, Any]:
            result: dict[str, Any] = cloudinary.uploader.destroy(
                public_id,
                resource_type=media_type.value,
                invalidate=True,  # purge CDN copies too
                **self._options,
            )
            return result

        try:
            result = await to_thread.run_sync(_destroy)
        except cloudinary.exceptions.Error as exc:
            logger.warning("cloudinary_delete_failed", error=str(exc), public_id=public_id)
            raise StorageError("Media deletion failed.") from exc

        if result.get("result") not in {"ok", "not found"}:
            raise StorageError("Media deletion failed.", details={"result": result.get("result")})
