"""Upload validation. The file's own bytes decide its type, never the client's
Content-Type header or filename, which are trivially spoofed.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

from app.core.config import Settings
from app.core.exceptions import AppError, PayloadTooLargeError, UnsupportedMediaTypeError
from app.storage.base import MediaType

SNIFF_BYTES = 32
_MP4_FAMILY_OFFSET = 4
_QUICKTIME_BRAND = b"qt  "


@dataclass(frozen=True, slots=True)
class DetectedMedia:
    media_type: MediaType
    mime: str


class EmptyFileError(AppError):
    code = "empty_file"

    def __init__(self) -> None:
        super().__init__("The uploaded file is empty.")


ALLOWED_MIME_TYPES = (
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "video/mp4",
    "video/quicktime",
    "video/webm",
)


_SIGNATURES: tuple[tuple[Callable[[bytes], bool], DetectedMedia], ...] = (
    (lambda h: h.startswith(b"\xff\xd8\xff"), DetectedMedia(MediaType.IMAGE, "image/jpeg")),
    (
        lambda h: h.startswith(b"\x89PNG\r\n\x1a\n"),
        DetectedMedia(MediaType.IMAGE, "image/png"),
    ),
    (lambda h: h.startswith((b"GIF87a", b"GIF89a")), DetectedMedia(MediaType.IMAGE, "image/gif")),
    (
        lambda h: h[:4] == b"RIFF" and h[8:12] == b"WEBP",
        DetectedMedia(MediaType.IMAGE, "image/webp"),
    ),
    (
        lambda h: h.startswith(b"\x1a\x45\xdf\xa3"),
        DetectedMedia(MediaType.VIDEO, "video/webm"),
    ),
)
# HEIC/AVIF images share the MP4 container; they aren't supported here.
_UNSUPPORTED_ISO_BRANDS = (b"hei", b"hev", b"mif", b"avi")


def _sniff_iso_bmff(header: bytes) -> DetectedMedia | None:
    """MP4 and MOV carry "ftyp" at bytes 4-8, followed by a brand."""
    if header[_MP4_FAMILY_OFFSET : _MP4_FAMILY_OFFSET + 4] != b"ftyp":
        return None
    brand = header[8:12]
    if brand == _QUICKTIME_BRAND:
        return DetectedMedia(MediaType.VIDEO, "video/quicktime")
    if brand.startswith(_UNSUPPORTED_ISO_BRANDS):
        return None
    return DetectedMedia(MediaType.VIDEO, "video/mp4")


def sniff(header: bytes) -> DetectedMedia | None:
    for matches, detected in _SIGNATURES:
        if matches(header):
            return detected
    return _sniff_iso_bmff(header)


def _size_of(file: BinaryIO) -> int:
    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    return size


def validate_upload(file: BinaryIO, settings: Settings) -> DetectedMedia:
    size = _size_of(file)
    if size == 0:
        raise EmptyFileError

    detected = sniff(file.read(SNIFF_BYTES))
    file.seek(0)
    if detected is None:
        raise UnsupportedMediaTypeError(
            "Unsupported file type.", details={"allowed": list(ALLOWED_MIME_TYPES)}
        )

    limit = (
        settings.max_video_bytes
        if detected.media_type is MediaType.VIDEO
        else settings.max_image_bytes
    )
    if size > limit:
        raise PayloadTooLargeError(
            f"{detected.media_type.value.capitalize()} files can be at most {limit} bytes.",
            details={"max_bytes": limit, "size_bytes": size},
        )
    return detected
