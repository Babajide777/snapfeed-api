"""Shared FastAPI dependencies."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import UnsupportedMediaTypeError
from app.db.session import get_session
from app.jobs.media.scheduler import MediaJobs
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
require_multipart = require_content_type("multipart/form-data")
