from app.core.config import Settings
from app.storage.base import MediaStorage, MediaType, StoredMedia


def build_media_storage(settings: Settings) -> MediaStorage:
    if settings.cloudinary_configured:
        from app.storage.cloudinary import CloudinaryStorage  # noqa: PLC0415

        return CloudinaryStorage(settings)

    from app.storage.unconfigured import UnconfiguredStorage  # noqa: PLC0415

    return UnconfiguredStorage()


__all__ = ["MediaStorage", "MediaType", "StoredMedia", "build_media_storage"]
