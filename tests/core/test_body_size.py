from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio

LIMIT = 1_000


@pytest.fixture
async def small_client(settings: Settings) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(
        settings.model_copy(
            update={
                "max_image_bytes": LIMIT,
                "max_video_bytes": LIMIT,
                "request_body_overhead_bytes": 0,
            }
        )
    )

    @app.post("/_echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    @app.post("/_form")
    async def form(request: Request) -> dict[str, int]:
        return {"fields": len(await request.form())}

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    await app.state.engine.dispose()


async def test_allows_bodies_within_the_limit(small_client: AsyncClient) -> None:
    response = await small_client.post("/_echo", content=b"x" * LIMIT)

    assert response.status_code == 200
    assert response.json() == {"size": LIMIT}


async def test_rejects_declared_oversized_body_without_reading_it(
    small_client: AsyncClient,
) -> None:
    response = await small_client.post("/_echo", content=b"x" * (LIMIT + 1))

    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "payload_too_large"
    assert error["details"] == {"max_bytes": LIMIT}
    assert error["request_id"] == response.headers["X-Request-ID"]


async def test_rejects_streamed_body_once_it_crosses_the_limit(
    small_client: AsyncClient,
) -> None:
    async def chunks() -> AsyncIterator[bytes]:  # no Content-Length: chunked transfer
        for _ in range(3):
            yield b"x" * 600

    response = await small_client.post("/_echo", content=chunks())

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


async def test_streamed_oversized_multipart_is_rejected(small_client: AsyncClient) -> None:
    boundary = b"b"
    body = (
        b"--"
        + boundary
        + b'\r\nContent-Disposition: form-data; name="f"; filename="a"\r\n\r\n'
        + b"x" * 2_000
        + b"\r\n--"
        + boundary
        + b"--\r\n"
    )

    async def chunks() -> AsyncIterator[bytes]:
        for i in range(0, len(body), 500):
            yield body[i : i + 500]

    response = await small_client.post(
        "/_form",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=b"},
    )

    assert response.status_code == 413


async def test_ignores_unparseable_content_length(small_client: AsyncClient) -> None:
    response = await small_client.post(
        "/_echo", content=b"x" * 10, headers={"Content-Length": "abc"}
    )

    assert response.status_code != 413
