import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import PostgresDsn

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio


async def test_health_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_when_database_reachable(client: AsyncClient) -> None:
    response = await client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "version": "0.1.0",
        "environment": "test",
        "checks": {"database": "ok"},
    }


async def test_not_ready_when_database_unreachable() -> None:
    settings = Settings(
        environment="test",
        log_level="WARNING",
        # Nothing listens on port 1, so the connection is refused immediately.
        database_url=PostgresDsn("postgresql+asyncpg://u:p@127.0.0.1:1/nope_test"),
    )
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/ready")
    await app.state.engine.dispose()

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"] == {"database": "fail"}
