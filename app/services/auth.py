"""Registration, login and refresh-token rotation."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.logging import get_logger
from app.core.security.passwords import hash_password, verify_password
from app.core.security.tokens import TokenSigner, hash_refresh_token, new_refresh_token
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.user import UserRepository
from app.schemas.auth import UserCreate

logger = get_logger(__name__)


class InvalidCredentialsError(AuthenticationError):
    code = "invalid_credentials"

    def __init__(self) -> None:
        # Deliberately the same message for unknown emails and wrong passwords.
        super().__init__("Incorrect email or password.")


class InvalidRefreshTokenError(AuthenticationError):
    code = "invalid_refresh_token"

    def __init__(self) -> None:
        super().__init__("The refresh token is invalid, expired or revoked.")


@dataclass(frozen=True, slots=True)
class TokenPair:
    access_token: str
    access_expires_in: int
    refresh_token: str
    refresh_expires_in: int


class AuthService:
    def __init__(self, session: AsyncSession, signer: TokenSigner, settings: Settings) -> None:
        self.session = session
        self.signer = signer
        self.users = UserRepository(session)
        self.refresh_tokens = RefreshTokenRepository(session)
        self._refresh_ttl = timedelta(days=settings.refresh_token_ttl_days)

    async def register(self, data: UserCreate) -> User:
        user = User(
            email=data.email,
            password_hash=hash_password(data.password),
            display_name=data.display_name,
        )
        try:
            user = await self.users.add(user)
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            if "uq_users_email" in str(exc.orig):
                raise ConflictError("An account with this email already exists.") from exc
            raise
        logger.info("user_registered", user_id=str(user.id))
        return user

    async def login(self, email: str, password: str) -> TokenPair:
        user = await self.users.get_by_email(email.strip())
        valid, upgraded_hash = verify_password(password, user.password_hash if user else None)
        if user is None or not valid or not user.is_active:
            logger.info("login_failed")
            raise InvalidCredentialsError
        if upgraded_hash is not None:
            user.password_hash = upgraded_hash
        pair = await self._issue(user.id, family_id=uuid.uuid4())
        await self.session.commit()
        logger.info("login_succeeded", user_id=str(user.id))
        return pair

    async def refresh(self, refresh_token: str) -> TokenPair:
        now = datetime.now(UTC)
        stored = await self.refresh_tokens.get_by_hash_for_update(hash_refresh_token(refresh_token))
        if stored is None:
            raise InvalidRefreshTokenError

        if stored.revoked_at is not None:
            # A rotated-out token came back: someone holds a stolen copy. End the
            # whole session so neither the thief nor the victim can keep using it.
            await self.refresh_tokens.revoke_family(stored.family_id, at=now)
            await self.session.commit()
            logger.warning(
                "refresh_token_reuse_detected",
                user_id=str(stored.user_id),
                family_id=str(stored.family_id),
            )
            raise InvalidRefreshTokenError

        user = await self.users.get(stored.user_id)
        if stored.expires_at <= now or user is None or not user.is_active:
            raise InvalidRefreshTokenError

        stored.revoked_at = now
        pair = await self._issue(user.id, family_id=stored.family_id, now=now)
        await self.session.commit()
        return pair

    async def logout(self, refresh_token: str) -> None:
        """Ends the session the token belongs to. Unknown tokens are ignored (idempotent)."""
        stored = await self.refresh_tokens.get_by_hash_for_update(hash_refresh_token(refresh_token))
        if stored is not None:
            await self.refresh_tokens.revoke_family(stored.family_id, at=datetime.now(UTC))
            await self.session.commit()

    async def get_active_user(self, user_id: uuid.UUID) -> User | None:
        user = await self.users.get(user_id)
        return user if user is not None and user.is_active else None

    async def _issue(
        self, user_id: uuid.UUID, *, family_id: uuid.UUID, now: datetime | None = None
    ) -> TokenPair:
        now = now or datetime.now(UTC)
        access = self.signer.create_access_token(user_id, now=now)
        raw_refresh = new_refresh_token()
        await self.refresh_tokens.add(
            RefreshToken(
                user_id=user_id,
                token_hash=hash_refresh_token(raw_refresh),
                family_id=family_id,
                expires_at=now + self._refresh_ttl,
            )
        )
        return TokenPair(
            access_token=access.token,
            access_expires_in=access.expires_in_seconds,
            refresh_token=raw_refresh,
            refresh_expires_in=int(self._refresh_ttl.total_seconds()),
        )
