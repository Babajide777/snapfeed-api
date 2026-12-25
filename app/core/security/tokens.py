"""Access tokens are short-lived signed JWTs. Refresh tokens are opaque random strings:
only their SHA-256 hash is stored, so a database leak doesn't expose usable tokens.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import Settings
from app.core.exceptions import AuthenticationError

ACCESS_TOKEN_TYPE = "access"  # noqa: S105 - a claim value, not a secret


@dataclass(frozen=True, slots=True)
class AccessToken:
    token: str
    expires_in_seconds: int


class InvalidTokenError(AuthenticationError):
    code = "invalid_token"

    def __init__(self, message: str = "The access token is invalid or has expired.") -> None:
        super().__init__(message)


class TokenSigner:
    def __init__(self, settings: Settings, secret: str) -> None:
        self._secret = secret
        self._algorithm = settings.jwt_algorithm
        self._issuer = settings.jwt_issuer
        self._audience = settings.jwt_audience
        self._ttl = timedelta(minutes=settings.access_token_ttl_minutes)

    def create_access_token(
        self, user_id: uuid.UUID, *, now: datetime | None = None
    ) -> AccessToken:
        issued_at = now or datetime.now(UTC)
        claims = {
            "sub": str(user_id),
            "type": ACCESS_TOKEN_TYPE,
            "iss": self._issuer,
            "aud": self._audience,
            "iat": issued_at,
            "nbf": issued_at,
            "exp": issued_at + self._ttl,
            "jti": uuid.uuid4().hex,
        }
        token = jwt.encode(claims, self._secret, algorithm=self._algorithm)
        return AccessToken(token=token, expires_in_seconds=int(self._ttl.total_seconds()))

    def decode_access_token(self, token: str) -> uuid.UUID:
        """Returns the user ID. Rejects bad signatures, other algorithms (including
        "none"), the wrong issuer or audience, expired tokens and other token types."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],
                issuer=self._issuer,
                audience=self._audience,
                options={"require": ["sub", "exp", "iat", "iss", "aud", "type"]},
            )
            if claims["type"] != ACCESS_TOKEN_TYPE:
                raise InvalidTokenError
            return uuid.UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError) as exc:
            raise InvalidTokenError from exc


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def resolve_jwt_secret(settings: Settings) -> str:
    """The configured secret, or a random per-process one for local and test runs."""
    if settings.jwt_secret_key is not None:
        return settings.jwt_secret_key.get_secret_value()
    return secrets.token_urlsafe(48)
