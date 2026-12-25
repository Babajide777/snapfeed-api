import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.models.refresh_token import RefreshToken
from app.models.user import User
from tests.conftest import PASSWORD, register_and_login

pytestmark = pytest.mark.anyio

AUTH = "/api/v1/auth"
ME = "/api/v1/users/me"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- register


async def test_register_creates_account(client: AsyncClient) -> None:
    response = await client.post(
        f"{AUTH}/register",
        json={"email": "  Ada@Example.COM ", "password": PASSWORD, "display_name": " Ada "},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "ada@example.com"
    assert body["display_name"] == "Ada"
    assert uuid.UUID(body["id"])
    assert "password" not in response.text
    assert "password_hash" not in body


async def test_password_is_stored_as_argon2_hash(
    client: AsyncClient, db_connection: AsyncConnection
) -> None:
    await register_and_login(client)

    stored = (await db_connection.execute(select(User.password_hash))).scalar_one()

    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


async def test_register_rejects_duplicate_email_case_insensitively(client: AsyncClient) -> None:
    await register_and_login(client, email="ada@example.com")

    response = await client.post(
        f"{AUTH}/register",
        json={"email": "ADA@example.com", "password": PASSWORD, "display_name": "Other"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": PASSWORD, "display_name": "Ada"},
        {"email": "ada@example.com", "password": "short", "display_name": "Ada"},
        {"email": "ada@example.com", "password": "x" * 129, "display_name": "Ada"},
        {"email": "ada@example.com", "password": PASSWORD, "display_name": "   "},
        {"email": "ada@example.com", "password": PASSWORD, "display_name": "x" * 51},
        {"email": "ada@example.com", "password": PASSWORD},
        {"email": "ada@example.com", "password": PASSWORD, "display_name": "A", "role": "admin"},
    ],
    ids=["bad-email", "short-pw", "long-pw", "blank-name", "long-name", "no-name", "extra"],
)
async def test_register_validates_input(client: AsyncClient, payload: dict[str, str]) -> None:
    response = await client.post(f"{AUTH}/register", json=payload)

    assert response.status_code == 422
    assert PASSWORD not in response.text  # never echoed back


# ---------------------------------------------------------------- login


async def test_login_returns_token_pair_with_no_store(client: AsyncClient) -> None:
    await register_and_login(client)

    response = await client.post(
        f"{AUTH}/login", data={"username": "ADA@example.com", "password": PASSWORD}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 15 * 60
    assert body["refresh_token_expires_in"] == 30 * 24 * 3600
    assert body["access_token"].count(".") == 2
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    ("username", "password"),
    [("ada@example.com", "wrong-password-123"), ("nobody@example.com", PASSWORD)],
    ids=["wrong-password", "unknown-email"],
)
async def test_login_failures_are_indistinguishable(
    client: AsyncClient, username: str, password: str
) -> None:
    await register_and_login(client)

    response = await client.post(f"{AUTH}/login", data={"username": username, "password": password})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    error = response.json()["error"]
    assert error["code"] == "invalid_credentials"
    assert error["message"] == "Incorrect email or password."


async def test_login_rejects_disabled_accounts(
    client: AsyncClient, db_connection: AsyncConnection
) -> None:
    await register_and_login(client)
    await db_connection.execute(update(User).values(is_active=False))

    response = await client.post(
        f"{AUTH}/login", data={"username": "ada@example.com", "password": PASSWORD}
    )

    assert response.status_code == 401


async def test_login_requires_form_encoding(client: AsyncClient) -> None:
    response = await client.post(
        f"{AUTH}/login", json={"username": "ada@example.com", "password": PASSWORD}
    )

    assert response.status_code == 415


# ---------------------------------------------------------------- current user


async def test_me_returns_the_authenticated_user(client: AsyncClient) -> None:
    tokens = await register_and_login(client)

    response = await client.get(ME, headers=_bearer(tokens["access_token"]))

    assert response.status_code == 200
    assert response.json()["email"] == "ada@example.com"


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer not-a-jwt"}, {"Authorization": "Basic YWRhOnB3"}],
    ids=["missing", "garbage", "wrong-scheme"],
)
async def test_me_requires_a_valid_token(client: AsyncClient, headers: dict[str, str]) -> None:
    response = await client.get(ME, headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] in {"unauthorized", "invalid_token"}


async def test_expired_access_token_is_rejected(app: FastAPI, client: AsyncClient) -> None:
    tokens = await register_and_login(client)
    me = (await client.get(ME, headers=_bearer(tokens["access_token"]))).json()
    stale = app.state.token_signer.create_access_token(
        uuid.UUID(me["id"]), now=datetime.now(UTC) - timedelta(hours=1)
    )

    response = await client.get(ME, headers=_bearer(stale.token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_token_for_disabled_or_deleted_user_is_rejected(
    client: AsyncClient, db_connection: AsyncConnection
) -> None:
    tokens = await register_and_login(client)
    await db_connection.execute(update(User).values(is_active=False))

    response = await client.get(ME, headers=_bearer(tokens["access_token"]))

    assert response.status_code == 401


# ---------------------------------------------------------------- refresh and logout


async def _refresh(client: AsyncClient, token: str) -> tuple[int, dict[str, str]]:
    response = await client.post(f"{AUTH}/refresh", json={"refresh_token": token})
    body: dict[str, str] = response.json()
    return response.status_code, body


async def test_refresh_rotates_the_token(client: AsyncClient) -> None:
    tokens = await register_and_login(client)

    status, new = await _refresh(client, tokens["refresh_token"])

    assert status == 200
    assert new["refresh_token"] != tokens["refresh_token"]
    assert (await client.get(ME, headers=_bearer(new["access_token"]))).status_code == 200
    # The old refresh token was used up.
    assert (await _refresh(client, tokens["refresh_token"]))[0] == 401


async def test_reusing_a_rotated_token_revokes_the_whole_session(client: AsyncClient) -> None:
    stolen = await register_and_login(client)
    _, rotated = await _refresh(client, stolen["refresh_token"])  # legitimate rotation

    status, body = await _refresh(client, stolen["refresh_token"])  # attacker replays

    assert status == 401
    assert body["error"]["code"] == "invalid_refresh_token"  # type: ignore[index]
    # The legitimate client's newer token is now dead too.
    assert (await _refresh(client, rotated["refresh_token"]))[0] == 401


async def test_sessions_are_independent(client: AsyncClient) -> None:
    first = await register_and_login(client)
    second = (
        await client.post(
            f"{AUTH}/login", data={"username": "ada@example.com", "password": PASSWORD}
        )
    ).json()

    await client.post(f"{AUTH}/logout", json={"refresh_token": first["refresh_token"]})

    assert (await _refresh(client, first["refresh_token"]))[0] == 401
    assert (await _refresh(client, second["refresh_token"]))[0] == 200


async def test_expired_refresh_token_is_rejected(
    client: AsyncClient, db_connection: AsyncConnection
) -> None:
    tokens = await register_and_login(client)
    await db_connection.execute(
        update(RefreshToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    assert (await _refresh(client, tokens["refresh_token"]))[0] == 401


@pytest.mark.parametrize("token", ["unknown-token", "x" * 256])
async def test_unknown_refresh_token_is_rejected(client: AsyncClient, token: str) -> None:
    assert (await _refresh(client, token))[0] == 401


async def test_logout_is_idempotent(client: AsyncClient) -> None:
    tokens = await register_and_login(client)

    for _ in range(2):
        response = await client.post(
            f"{AUTH}/logout", json={"refresh_token": tokens["refresh_token"]}
        )
        assert response.status_code == 204

    unknown = await client.post(f"{AUTH}/logout", json={"refresh_token": "never-issued"})
    assert unknown.status_code == 204


async def test_refresh_tokens_are_stored_hashed(
    client: AsyncClient, db_connection: AsyncConnection
) -> None:
    tokens = await register_and_login(client)

    stored = (await db_connection.execute(select(RefreshToken.token_hash))).scalar_one()

    assert stored != tokens["refresh_token"]
    assert len(stored) == 64


async def test_login_upgrades_hashes_made_with_older_parameters(
    client: AsyncClient, db_connection: AsyncConnection
) -> None:
    from pwdlib.hashers.argon2 import Argon2Hasher  # noqa: PLC0415

    await register_and_login(client)
    weak = Argon2Hasher(time_cost=1, memory_cost=8 * 1024).hash(PASSWORD)
    await db_connection.execute(update(User).values(password_hash=weak))

    response = await client.post(
        f"{AUTH}/login", data={"username": "ada@example.com", "password": PASSWORD}
    )

    assert response.status_code == 200
    stored = (await db_connection.execute(select(User.password_hash))).scalar_one()
    assert stored != weak
    assert stored.startswith("$argon2id$")
