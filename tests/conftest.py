import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import PostgresDsn
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.main import create_app
from tests.fakes import InMemoryMediaJobs, InMemoryMediaStorage

# Tests never read DATABASE_URL, so they can't touch a dev or prod database by accident.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://snapfeed:snapfeed@localhost:5432/snapfeed_test",
)
if not TEST_DATABASE_URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against non-test database: {TEST_DATABASE_URL}")


def alembic_config() -> Config:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    """Builds the schema from the real migrations once per run, then tears it down.

    Running downgrade at the end means every test run also proves the migrations reverse.
    """
    config = alembic_config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield
    command.downgrade(config, "base")


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        log_json=False,
        log_level="WARNING",
        database_url=PostgresDsn(TEST_DATABASE_URL),
    )


@pytest.fixture
async def db_connection() -> AsyncIterator[AsyncConnection]:
    """A connection inside an outer transaction that's rolled back after each test."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        yield connection
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
async def db_session(db_connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    """A session for service and repository tests; commits become savepoint releases."""
    async with AsyncSession(
        bind=db_connection,
        expire_on_commit=False,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    ) as session:
        yield session


@pytest.fixture
def media_storage() -> InMemoryMediaStorage:
    return InMemoryMediaStorage()


@pytest.fixture
def media_jobs() -> InMemoryMediaJobs:
    return InMemoryMediaJobs()


@pytest.fixture
def app(
    settings: Settings,
    db_connection: AsyncConnection,
    media_storage: InMemoryMediaStorage,
    media_jobs: InMemoryMediaJobs,
) -> FastAPI:
    app = create_app(settings)
    app.state.media_storage = media_storage
    app.state.media_jobs = media_jobs
    # Sessions join the test transaction; their commits become savepoint releases,
    # so tests run real commit paths and still leave the database untouched.
    app.state.sessionmaker = async_sessionmaker(
        bind=db_connection,
        expire_on_commit=False,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    )
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    await app.state.engine.dispose()


# ---------------------------------------------------------------- authentication helpers

PASSWORD = "correct-horse-battery"


async def register_and_login(
    client: AsyncClient, email: str = "ada@example.com", display_name: str = "Ada"
) -> dict[str, str]:
    """Creates an account and returns its token response."""
    created = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": display_name},
    )
    assert created.status_code == 201, created.text
    login = await client.post("/api/v1/auth/login", data={"username": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    tokens: dict[str, str] = login.json()
    return tokens


@pytest.fixture
async def auth_headers(client: AsyncClient) -> dict[str, str]:
    tokens = await register_and_login(client)
    return {"Authorization": f"Bearer {tokens['access_token']}"}
