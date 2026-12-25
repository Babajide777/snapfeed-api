import io

import pytest

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError, UnsupportedMediaTypeError
from app.services.media import EmptyFileError, sniff, validate_upload
from app.storage.base import MediaType
from tests import factories as f


@pytest.mark.parametrize(
    ("data", "media_type", "mime"),
    [
        (f.JPEG, MediaType.IMAGE, "image/jpeg"),
        (f.PNG, MediaType.IMAGE, "image/png"),
        (f.GIF, MediaType.IMAGE, "image/gif"),
        (f.WEBP, MediaType.IMAGE, "image/webp"),
        (f.MP4, MediaType.VIDEO, "video/mp4"),
        (f.MOV, MediaType.VIDEO, "video/quicktime"),
        (f.WEBM, MediaType.VIDEO, "video/webm"),
    ],
)
def test_sniff_detects_supported_types(data: bytes, media_type: MediaType, mime: str) -> None:
    detected = sniff(data[:32])

    assert detected is not None
    assert (detected.media_type, detected.mime) == (media_type, mime)


@pytest.mark.parametrize("data", [f.PDF, f.HEIC, b"hello world", b""])
def test_sniff_rejects_unsupported_types(data: bytes) -> None:
    assert sniff(data[:32]) is None


def test_validate_upload_rewinds_the_file() -> None:
    file = io.BytesIO(f.PNG)

    validate_upload(file, Settings(environment="test"))

    assert file.tell() == 0


def test_validate_upload_rejects_empty_and_unknown_files() -> None:
    settings = Settings(environment="test")
    with pytest.raises(EmptyFileError):
        validate_upload(io.BytesIO(b""), settings)
    with pytest.raises(UnsupportedMediaTypeError):
        validate_upload(io.BytesIO(f.PDF), settings)


def test_validate_upload_applies_per_type_size_limits() -> None:
    settings = Settings(environment="test", max_image_bytes=50, max_video_bytes=500)

    with pytest.raises(PayloadTooLargeError) as exc:
        validate_upload(io.BytesIO(f.PNG), settings)  # 72 bytes > 50
    assert exc.value.details == {"max_bytes": 50, "size_bytes": len(f.PNG)}

    assert validate_upload(io.BytesIO(f.MP4), settings).media_type is MediaType.VIDEO
