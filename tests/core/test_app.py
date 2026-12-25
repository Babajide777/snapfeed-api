"""Cross-cutting behaviour: request IDs, error envelope, docs toggling, CORS."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.main import create_app

pytestmark = pytest.mark.anyio


async def test_generates_request_id_when_missing(client: AsyncClient) -> None:
    response = await client.get("/health")

    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32


async def test_echoes_valid_incoming_request_id(client: AsyncClient) -> None:
    response = await client.get("/health", headers={"X-Request-ID": "abc-123"})

    assert response.headers["X-Request-ID"] == "abc-123"


async def test_replaces_malformed_incoming_request_id(client: AsyncClient) -> None:
    response = await client.get("/health", headers={"X-Request-ID": "bad id<script>"})

    assert response.headers["X-Request-ID"] != "bad id<script>"


async def test_unknown_route_uses_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["X-Request-ID"]


async def test_app_error_and_unhandled_error_envelopes(app: FastAPI) -> None:
    @app.get("/_missing")
    async def missing() -> None:
        raise NotFoundError("Post not found.", details={"id": 1})

    @app.get("/_boom")
    async def boom() -> None:
        raise RuntimeError("kaboom")

    @app.get("/_typed/{n}")
    async def typed(n: int) -> int:
        return n

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        missing_resp = await client.get("/_missing")
        boom_resp = await client.get("/_boom")
        invalid_resp = await client.get("/_typed/not-a-number")

    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"] == {
        "code": "not_found",
        "message": "Post not found.",
        "details": {"id": 1},
        "request_id": missing_resp.headers["X-Request-ID"],
    }

    assert boom_resp.status_code == 500
    assert boom_resp.json()["error"]["code"] == "internal_error"
    assert "kaboom" not in boom_resp.text  # internals never leak

    assert invalid_resp.status_code == 422
    invalid_error = invalid_resp.json()["error"]
    assert invalid_error["code"] == "validation_error"
    assert invalid_error["details"] == [
        {
            "loc": ["path", "n"],
            "msg": "Input should be a valid integer, unable to parse string as an integer",
            "type": "int_parsing",
        }
    ]


async def test_docs_disabled_in_production() -> None:
    app = create_app(
        Settings(environment="production", log_level="WARNING", jwt_secret_key=SecretStr("s" * 48))
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404


async def test_cors_allows_configured_origin_only() -> None:
    app = create_app(
        Settings(environment="test", log_level="WARNING", cors_origins=["https://snapfeed.app"])
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        allowed = await client.get("/health", headers={"Origin": "https://snapfeed.app"})
        blocked = await client.get("/health", headers={"Origin": "https://evil.example"})

    assert allowed.headers["access-control-allow-origin"] == "https://snapfeed.app"
    assert "access-control-allow-origin" not in blocked.headers


async def test_lifespan_runs_startup_and_shutdown(app: FastAPI) -> None:
    async with app.router.lifespan_context(app):
        pass
