"""Application factory and ASGI entrypoint (`uvicorn app.main:app`)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from app.api import health
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    REQUEST_ID_HEADER,
    MaxBodySizeMiddleware,
    RequestContextMiddleware,
)
from app.core.security.tokens import TokenSigner, resolve_jwt_secret
from app.db.session import create_engine, create_sessionmaker
from app.jobs.media.scheduler import CeleryMediaJobs
from app.storage import build_media_storage

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info("startup", environment=settings.environment, version=settings.app_version)
    yield
    await app.state.engine.dispose()
    logger.info("shutdown")


def _operation_id(route: APIRoute) -> str:
    """Stable, readable operation IDs (e.g. `posts-create_post`) for generated clients."""
    return f"{route.tags[0]}-{route.name}" if route.tags else route.name


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings
    app.state.engine = create_engine(settings)
    app.state.sessionmaker = create_sessionmaker(app.state.engine)
    app.state.media_storage = build_media_storage(settings)
    app.state.media_jobs = CeleryMediaJobs()
    app.state.token_signer = TokenSigner(settings, resolve_jwt_secret(settings))
    if settings.jwt_secret_key is None:
        logger.warning("jwt_secret_generated", hint="set JWT_SECRET_KEY to keep tokens valid")
    if not settings.cloudinary_configured:
        logger.warning("media_storage_not_configured")

    # Middleware order: the last one added runs first, so request context wraps everything.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
            expose_headers=[REQUEST_ID_HEADER],
        )
    app.add_middleware(MaxBodySizeMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
