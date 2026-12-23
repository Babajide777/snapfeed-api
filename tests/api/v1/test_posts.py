import uuid

import pytest
from httpx import AsyncClient

from app.schemas.error import ErrorResponse

pytestmark = pytest.mark.anyio

POSTS = "/api/v1/posts"


async def _create(client: AsyncClient, caption: str) -> dict[str, str]:
    response = await client.post(POSTS, json={"caption": caption})
    assert response.status_code == 201
    body: dict[str, str] = response.json()
    return body


async def test_create_post(client: AsyncClient) -> None:
    response = await client.post(POSTS, json={"caption": "  First light  "})

    assert response.status_code == 201
    body = response.json()
    assert body["caption"] == "First light"
    assert uuid.UUID(body["id"])
    assert body["created_at"] and body["updated_at"]
    assert response.headers["Location"] == f"http://test{POSTS}/{body['id']}"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"caption": ""},
        {"caption": "   "},
        {"caption": "x" * 2201},
        {"caption": 123},
        {"caption": "ok", "unexpected": "field"},
    ],
)
async def test_create_post_rejects_invalid_payloads(
    client: AsyncClient, payload: dict[str, object]
) -> None:
    response = await client.post(POSTS, json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert all("input" not in detail for detail in error["details"])


async def test_create_post_accepts_max_length_caption(client: AsyncClient) -> None:
    response = await client.post(POSTS, json={"caption": "x" * 2200})

    assert response.status_code == 201


async def test_get_post(client: AsyncClient) -> None:
    created = await _create(client, "Hello")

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


async def test_list_posts_paginates_with_cursor(client: AsyncClient) -> None:
    created_ids = {(await _create(client, f"post {i}"))["id"] for i in range(3)}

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


async def test_writes_are_isolated_between_tests(client: AsyncClient) -> None:
    """Every test starts with an empty table because each runs in a rolled-back transaction."""
    assert (await client.get(POSTS)).json()["items"] == []


@pytest.mark.parametrize(
    "headers",
    [{"Content-Type": "text/plain"}, {"Content-Type": "application/x-www-form-urlencoded"}, {}],
)
async def test_create_post_rejects_non_json_body(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    response = await client.post(POSTS, content=b'{"caption": "hi"}', headers=headers)

    assert response.status_code == 415
    ErrorResponse.model_validate(response.json())
    assert response.json()["error"]["code"] == "unsupported_media_type"


async def test_create_post_accepts_json_with_charset(client: AsyncClient) -> None:
    response = await client.post(
        POSTS,
        content=b'{"caption": "hi"}',
        headers={"Content-Type": "application/json; charset=utf-8"},
    )

    assert response.status_code == 201
