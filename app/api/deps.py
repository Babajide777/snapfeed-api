"""Shared FastAPI dependencies."""

from collections.abc import Callable
from typing import Annotated

import structlog
from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, UnsupportedMediaTypeError
from app.core.security.tokens import TokenSigner
from app.db.session import get_session
from app.jobs.media.scheduler import MediaJobs
from app.models.user import User
from app.services.auth import AuthService
from app.services.post import PostService
from app.storage import MediaStorage


def get_app_settings(request: Request) -> Settings:
    """Settings the running app was built with (lets tests inject their own)."""
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_media_storage(request: Request) -> MediaStorage:
    storage: MediaStorage = request.app.state.media_storage
    return storage


MediaStorageDep = Annotated[MediaStorage, Depends(get_media_storage)]


def get_media_jobs(request: Request) -> MediaJobs:
    jobs: MediaJobs = request.app.state.media_jobs
    return jobs


MediaJobsDep = Annotated[MediaJobs, Depends(get_media_jobs)]


def get_post_service(
    session: SessionDep, storage: MediaStorageDep, jobs: MediaJobsDep, settings: SettingsDep
) -> PostService:
    return PostService(session, storage, jobs, settings)


PostServiceDep = Annotated[PostService, Depends(get_post_service)]


def require_content_type(expected: str) -> Callable[[Request], None]:
    """Dependency factory: reject bodies of any other media type with 415, not 422."""

    def _check(request: Request) -> None:
        media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type != expected:
            raise UnsupportedMediaTypeError(
                f"Request body must be {expected}.", details={"expected": expected}
            )

    return _check


require_json = require_content_type("application/json")
require_form = require_content_type("application/x-www-form-urlencoded")
require_multipart = require_content_type("multipart/form-data")


# ---------------------------------------------------------------- authentication

# auto_error=False so a missing token produces our 401 envelope, not FastAPI's default.
_bearer = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def get_token_signer(request: Request) -> TokenSigner:
    signer: TokenSigner = request.app.state.token_signer
    return signer


TokenSignerDep = Annotated[TokenSigner, Depends(get_token_signer)]


def get_auth_service(
    session: SessionDep, signer: TokenSignerDep, settings: SettingsDep
) -> AuthService:
    return AuthService(session, signer, settings)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_user(
    token: Annotated[str | None, Depends(_bearer)],
    signer: TokenSignerDep,
    auth: AuthServiceDep,
) -> User:
    if token is None:
        raise AuthenticationError("Not authenticated.")
    user = await auth.get_active_user(signer.decode_access_token(token))
    if user is None:
        raise AuthenticationError("The account no longer exists or is disabled.")
    # Every log line for the rest of the request carries the user ID.
    structlog.contextvars.bind_contextvars(user_id=str(user.id))
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]
