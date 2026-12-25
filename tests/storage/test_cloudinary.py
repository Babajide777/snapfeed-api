import io
from typing import Any

import cloudinary.exceptions
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import StorageError, StorageUnavailableError
from app.storage import build_media_storage
from app.storage.base import MediaType
from app.storage.cloudinary import CloudinaryStorage
from app.storage.unconfigured import UnconfiguredStorage

pytestmark = pytest.mark.anyio


@pytest.fixture
def cloudinary_settings() -> Settings:
    return Settings(
        environment="test",
        cloudinary_cloud_name="demo",
        cloudinary_api_key="key",
        cloudinary_api_secret=SecretStr("secret"),
        cloudinary_folder="snapfeed/test",
    )


def test_builds_cloudinary_storage_only_when_configured(cloudinary_settings: Settings) -> None:
    assert isinstance(build_media_storage(cloudinary_settings), CloudinaryStorage)
    assert isinstance(build_media_storage(Settings(environment="test")), UnconfiguredStorage)


def test_cloudinary_storage_requires_credentials() -> None:
    with pytest.raises(ValueError, match="not configured"):
        CloudinaryStorage(Settings(environment="test"))


async def test_unconfigured_storage_returns_503() -> None:
    storage = UnconfiguredStorage()
    with pytest.raises(StorageUnavailableError):
        await storage.upload(io.BytesIO(b"x"), filename="a.png", media_type=MediaType.IMAGE)
    with pytest.raises(StorageUnavailableError):
        await storage.delete("id", media_type=MediaType.IMAGE)


async def test_upload_maps_response_and_passes_per_call_credentials(
    cloudinary_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_upload(file: Any, **options: Any) -> dict[str, Any]:
        calls.append(options)
        return {
            "public_id": "snapfeed/test/abc",
            "secure_url": "https://res.cloudinary.com/demo/video/upload/v1/snapfeed/test/abc.mp4",
            "resource_type": "video",
            "format": "mp4",
            "bytes": 2048,
            "width": 1280,
            "height": 720,
            "duration": 3,
        }

    monkeypatch.setattr(cloudinary.uploader, "upload", fake_upload)

    media = await CloudinaryStorage(cloudinary_settings).upload(
        io.BytesIO(b"data"), filename="clip.mp4", media_type=MediaType.VIDEO
    )

    assert media.public_id == "snapfeed/test/abc"
    assert media.url.startswith("https://")
    assert (media.width, media.height, media.duration_seconds) == (1280, 720, 3.0)
    options = calls[0]
    assert options["resource_type"] == "video"
    assert options["folder"] == "snapfeed/test"
    assert options["api_secret"] == "secret"
    assert options["overwrite"] is False


async def test_upload_wraps_sdk_errors(
    cloudinary_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(file: Any, **options: Any) -> dict[str, Any]:
        raise cloudinary.exceptions.BadRequest("Invalid image file")

    monkeypatch.setattr(cloudinary.uploader, "upload", boom)

    with pytest.raises(StorageError):
        await CloudinaryStorage(cloudinary_settings).upload(
            io.BytesIO(b"x"), filename="a.png", media_type=MediaType.IMAGE
        )


@pytest.mark.parametrize("result", ["ok", "not found"])
async def test_delete_is_idempotent(
    cloudinary_settings: Settings, monkeypatch: pytest.MonkeyPatch, result: str
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_destroy(public_id: str, **options: Any) -> dict[str, str]:
        calls.append({"public_id": public_id, **options})
        return {"result": result}

    monkeypatch.setattr(cloudinary.uploader, "destroy", fake_destroy)

    await CloudinaryStorage(cloudinary_settings).delete("p1", media_type=MediaType.IMAGE)

    assert calls[0]["public_id"] == "p1"
    assert calls[0]["invalidate"] is True


async def test_delete_raises_on_unexpected_result_or_sdk_error(
    cloudinary_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = CloudinaryStorage(cloudinary_settings)

    monkeypatch.setattr(cloudinary.uploader, "destroy", lambda *_a, **_k: {"result": "error"})
    with pytest.raises(StorageError):
        await storage.delete("p1", media_type=MediaType.IMAGE)

    def boom(*_a: Any, **_k: Any) -> dict[str, str]:
        raise cloudinary.exceptions.Error("network")

    monkeypatch.setattr(cloudinary.uploader, "destroy", boom)
    with pytest.raises(StorageError):
        await storage.delete("p1", media_type=MediaType.IMAGE)
