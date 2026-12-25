import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.security.passwords import hash_password, verify_password
from app.core.security.tokens import (
    InvalidTokenError,
    TokenSigner,
    hash_refresh_token,
    new_refresh_token,
    resolve_jwt_secret,
)

SECRET = "s" * 48


@pytest.fixture
def signer() -> TokenSigner:
    return TokenSigner(Settings(environment="test"), SECRET)


# ---------------------------------------------------------------- passwords


def test_password_hash_is_argon2id_and_verifies() -> None:
    hashed = hash_password("correct horse battery staple")

    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse battery staple", hashed) == (True, None)
    assert verify_password("wrong password!!", hashed)[0] is False


def test_hashes_are_salted() -> None:
    assert hash_password("same password here") != hash_password("same password here")


def test_unknown_user_still_runs_a_hash_and_fails() -> None:
    assert verify_password("anything at all", None) == (False, None)


# ---------------------------------------------------------------- access tokens


def test_access_token_round_trips(signer: TokenSigner) -> None:
    user_id = uuid.uuid4()

    token = signer.create_access_token(user_id)

    assert token.expires_in_seconds == 15 * 60
    assert signer.decode_access_token(token.token) == user_id


def test_expired_token_is_rejected(signer: TokenSigner) -> None:
    stale = signer.create_access_token(uuid.uuid4(), now=datetime.now(UTC) - timedelta(hours=1))

    with pytest.raises(InvalidTokenError):
        signer.decode_access_token(stale.token)


def test_token_signed_with_another_key_is_rejected(signer: TokenSigner) -> None:
    other = TokenSigner(Settings(environment="test"), "x" * 48)

    with pytest.raises(InvalidTokenError):
        signer.decode_access_token(other.create_access_token(uuid.uuid4()).token)


def _forge(signer: TokenSigner, **overrides: object) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": str(uuid.uuid4()),
        "type": "access",
        "iss": "snapfeed-api",
        "aud": "snapfeed",
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, SECRET, algorithm="HS256")


@pytest.mark.parametrize(
    "overrides",
    [
        {"type": "refresh"},
        {"iss": "someone-else"},
        {"aud": "another-app"},
        {"sub": "not-a-uuid"},
        {"sub": None},
        {"exp": None},
    ],
    ids=["wrong-type", "wrong-issuer", "wrong-audience", "bad-subject", "no-subject", "no-exp"],
)
def test_tampered_claims_are_rejected(signer: TokenSigner, overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidTokenError):
        signer.decode_access_token(_forge(signer, **overrides))


def test_unsigned_alg_none_token_is_rejected(signer: TokenSigner) -> None:
    unsigned = jwt.encode(
        {"sub": str(uuid.uuid4()), "type": "access", "exp": 9999999999}, None, algorithm="none"
    )

    with pytest.raises(InvalidTokenError):
        signer.decode_access_token(unsigned)


def test_garbage_is_rejected(signer: TokenSigner) -> None:
    with pytest.raises(InvalidTokenError):
        signer.decode_access_token("not.a.jwt")


# ---------------------------------------------------------------- refresh tokens and config


def test_refresh_tokens_are_random_and_hashed() -> None:
    token = new_refresh_token()

    assert len(token) >= 43
    assert token != new_refresh_token()
    assert hash_refresh_token(token) == hash_refresh_token(token)
    assert hash_refresh_token(token) != token
    assert len(hash_refresh_token(token)) == 64


def test_jwt_secret_required_when_deployed() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(environment="production")
    with pytest.raises(ValidationError):
        Settings(environment="test", jwt_secret_key=SecretStr("too-short"))


def test_configured_secret_is_used_and_local_secret_is_random() -> None:
    configured = Settings(environment="production", jwt_secret_key=SecretStr(SECRET))

    assert resolve_jwt_secret(configured) == SECRET
    local = Settings(environment="local")
    assert resolve_jwt_secret(local) != resolve_jwt_secret(local)


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_jwt_secret_counts_as_unset(blank: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", blank)

    assert Settings(environment="local").jwt_secret_key is None
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY must be set"):
        Settings(environment="production")
