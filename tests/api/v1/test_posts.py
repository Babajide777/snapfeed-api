import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.schemas.error import ErrorResponse
from tests import factories as f
from tests.conftest import register_and_login
from tests.fakes import InMemoryMediaJobs, InMemoryMediaStorage

pytestmark = pytest.mark.anyio

POSTS = "/api/v1/posts"


async def _upload(
    client: AsyncClient,
    data: bytes = f.PNG,
    *,
    headers: dict[str, str],
    filename: str = "photo.png",
    content_type: str = "image/png",
    caption: str | None = None,
) -> Any:
    form = {"caption": caption} if caption is not None else {}
    return await client.post(
        POSTS, files={"file": (filename, data, content_type)}, data=form, headers=headers
    )


async def _create(
    client: AsyncClient, headers: dict[str, str], caption: str | None = "Hello"
) -> dict[str, Any]:
    response = await _upload(client, caption=caption, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


# ---------------------------------------------------------------- create


async def test_create_image_post(
    auth_headers: dict[str, str], client: AsyncClient, media_storage: InMemoryMediaStorage
) -> None:
    response = await _upload(client, caption="  First light  ", headers=auth_headers)

    assert response.status_code == 201
    body = response.json()
    assert body["caption"] == "First light"
    assert uuid.UUID(body["id"])
    assert body["media"] == {
        "url": "https://res.cloudinary.test/image/upload/snapfeed/posts/test-1.png",
        "type": "image",
        "format": "png",
        "bytes": len(f.PNG),
        "width": 1,
        "height": 1,
        "duration_seconds": None,
    }
    assert response.headers["Location"] == f"http://test{POSTS}/{body['id']}"
    assert list(media_storage.files) == ["snapfeed/posts/test-1"]


async def test_create_video_post(auth_headers: dict[str, str], client: AsyncClient) -> None:
    response = await _upload(
        client, f.MP4, headers=auth_headers, filename="clip.mp4", content_type="video/mp4"
    )

    assert response.status_code == 201
    media = response.json()["media"]
    assert media["type"] == "video"
    assert media["duration_seconds"] == 1.5


@pytest.mark.parametrize("caption", [None, "", "   "])
async def test_caption_is_optional(
    auth_headers: dict[str, str], client: AsyncClient, caption: str | None
) -> None:
    response = await _upload(client, caption=caption, headers=auth_headers)

    assert response.status_code == 201
    assert response.json()["caption"] is None


async def test_caption_max_length(auth_headers: dict[str, str], client: AsyncClient) -> None:
    assert (await _upload(client, caption="x" * 2200, headers=auth_headers)).status_code == 201

    too_long = await _upload(client, caption="x" * 2201, headers=auth_headers)
    assert too_long.status_code == 422
    assert too_long.json()["error"]["code"] == "validation_error"


async def test_type_comes_from_bytes_not_the_declared_content_type(
    auth_headers: dict[str, str], client: AsyncClient, media_storage: InMemoryMediaStorage
) -> None:
    # A PDF renamed to .png and labelled image/png is still a PDF.
    response = await _upload(
        client, f.PDF, headers=auth_headers, filename="evil.png", content_type="image/png"
    )

    assert response.status_code == 415
    error = ErrorResponse.model_validate(response.json()).error
    assert error.code == "unsupported_media_type"
    assert error.details is not None
    assert "image/png" in error.details["allowed"]
    assert media_storage.files == {}


async def test_rejects_empty_file(auth_headers: dict[str, str], client: AsyncClient) -> None:
    response = await _upload(client, b"", headers=auth_headers)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_file"


async def test_rejects_oversized_file_before_uploading(
    auth_headers: dict[str, str],
    app: FastAPI,
    client: AsyncClient,
    media_storage: InMemoryMediaStorage,
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"max_image_bytes": 10})

    response = await _upload(client, headers=auth_headers)

    assert response.status_code == 413
    assert response.json()["error"]["details"]["max_bytes"] == 10
    assert media_storage.files == {}


async def test_requires_a_file(auth_headers: dict[str, str], client: AsyncClient) -> None:
    response = await client.post(
        POSTS, headers=auth_headers, data={"caption": "no file"}, files={"x": ("x", b"x")}
    )

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["loc"] == ["body", "file"]


@pytest.mark.parametrize(
    ("content", "headers"),
    [
        (b'{"caption": "hi"}', {"Content-Type": "application/json"}),
        (b"caption=hi", {"Content-Type": "application/x-www-form-urlencoded"}),
        (b"hi", {}),
    ],
)
async def test_rejects_non_multipart_bodies(
    auth_headers: dict[str, str], client: AsyncClient, content: bytes, headers: dict[str, str]
) -> None:
    response = await client.post(POSTS, content=content, headers={**auth_headers, **headers})

    assert response.status_code == 415
    assert response.json()["error"]["details"] == {"expected": "multipart/form-data"}


async def test_storage_failure_returns_502(
    auth_headers: dict[str, str], client: AsyncClient, media_storage: InMemoryMediaStorage
) -> None:
    media_storage.fail_uploads = True

    response = await _upload(client, headers=auth_headers)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "storage_error"


async def test_unconfigured_storage_returns_503(
    auth_headers: dict[str, str], app: FastAPI, client: AsyncClient
) -> None:
    from app.storage.unconfigured import UnconfiguredStorage  # noqa: PLC0415

    app.state.media_storage = UnconfiguredStorage()

    response = await _upload(client, headers=auth_headers)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "storage_unavailable"


# ---------------------------------------------------------------- read


async def test_get_post(auth_headers: dict[str, str], client: AsyncClient) -> None:
    created = await _create(client, auth_headers)

    response = await client.get(f"{POSTS}/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created


async def test_get_post_not_found(client: AsyncClient) -> None:
    missing = uuid.uuid4()

    response = await client.get(f"{POSTS}/{missing}")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["details"] == {"post_id": str(missing)}


async def test_get_post_rejects_non_uuid_id(client: AsyncClient) -> None:
    response = await client.get(f"{POSTS}/not-a-uuid")

    assert response.status_code == 422


async def test_list_posts_empty(client: AsyncClient) -> None:
    response = await client.get(POSTS)

    assert response.status_code == 200
    assert response.json() == {"items": [], "next_cursor": None}


async def test_list_posts_paginates_with_cursor(
    auth_headers: dict[str, str], client: AsyncClient
) -> None:
    created_ids = {(await _create(client, auth_headers, f"post {i}"))["id"] for i in range(3)}

    first = (await client.get(POSTS, params={"limit": 2})).json()
    second = (await client.get(POSTS, params={"limit": 2, "cursor": first["next_cursor"]})).json()

    assert len(first["items"]) == 2
    assert first["next_cursor"] is not None
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert {p["id"] for p in first["items"] + second["items"]} == created_ids


@pytest.mark.parametrize("limit", [0, 101, -1])
async def test_list_posts_rejects_out_of_range_limit(client: AsyncClient, limit: int) -> None:
    response = await client.get(POSTS, params={"limit": limit})

    assert response.status_code == 422


async def test_list_posts_rejects_invalid_cursor(client: AsyncClient) -> None:
    response = await client.get(POSTS, params={"cursor": "garbage"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


# ---------------------------------------------------------------- delete


async def test_delete_post(
    auth_headers: dict[str, str], client: AsyncClient, media_jobs: InMemoryMediaJobs
) -> None:
    created = await _create(client, auth_headers)

    response = await client.delete(f"{POSTS}/{created['id']}", headers=auth_headers)

    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(f"{POSTS}/{created['id']}")).status_code == 404
    assert media_jobs.scheduled_deletes == ["snapfeed/posts/test-1"]


async def test_delete_post_succeeds_when_queue_is_down(
    auth_headers: dict[str, str], client: AsyncClient, media_jobs: InMemoryMediaJobs
) -> None:
    created = await _create(client, auth_headers)
    media_jobs.fail = True

    response = await client.delete(f"{POSTS}/{created['id']}", headers=auth_headers)

    assert response.status_code == 204


async def test_delete_post_not_found(auth_headers: dict[str, str], client: AsyncClient) -> None:
    response = await client.delete(f"{POSTS}/{uuid.uuid4()}", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# ---------------------------------------------------------------- authentication


async def test_create_requires_authentication(client: AsyncClient) -> None:
    response = await client.post(POSTS, files={"file": ("a.png", f.PNG, "image/png")})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_delete_requires_authentication(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    created = await _create(client, auth_headers)

    response = await client.delete(f"{POSTS}/{created['id']}")

    assert response.status_code == 401


async def test_cannot_delete_someone_elses_post(
    client: AsyncClient, auth_headers: dict[str, str], media_jobs: InMemoryMediaJobs
) -> None:
    created = await _create(client, auth_headers)
    other = await register_and_login(client, email="eve@example.com", display_name="Eve")

    response = await client.delete(
        f"{POSTS}/{created['id']}", headers={"Authorization": f"Bearer {other['access_token']}"}
    )

    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "forbidden"
    assert error["message"] == "You can only delete your own posts."
    assert (await client.get(f"{POSTS}/{created['id']}")).status_code == 200
    assert media_jobs.scheduled_deletes == []


async def test_owner_can_still_delete_after_a_forbidden_attempt(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    created = await _create(client, auth_headers)
    other = await register_and_login(client, email="eve@example.com", display_name="Eve")
    await client.delete(
        f"{POSTS}/{created['id']}", headers={"Authorization": f"Bearer {other['access_token']}"}
    )

    response = await client.delete(f"{POSTS}/{created['id']}", headers=auth_headers)

    assert response.status_code == 204


async def test_reads_are_public(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    created = await _create(client, auth_headers)

    assert (await client.get(POSTS)).status_code == 200
    assert (await client.get(f"{POSTS}/{created['id']}")).status_code == 200


async def test_post_shows_its_author(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    me = (await client.get("/api/v1/users/me", headers=auth_headers)).json()

    created = await _create(client, auth_headers)

    assert created["author"] == {"id": me["id"], "display_name": "Ada"}
    listed = (await client.get(POSTS)).json()["items"][0]
    assert listed["author"] == created["author"]


async def test_writes_are_isolated_between_tests(client: AsyncClient) -> None:
    """Every test starts with an empty table because each runs in a rolled-back transaction."""
    assert (await client.get(POSTS)).json()["items"] == []
