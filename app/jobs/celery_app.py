"""Celery application.

Run a worker locally with:
    uv run celery -A app.jobs.celery_app worker --loglevel=INFO
"""

from typing import Any

from celery import Celery
from celery.signals import setup_logging

from app.core.config import get_settings
from app.core.logging import configure_logging

# New job modules are registered here.
TASK_MODULES = ["app.jobs.media.tasks"]


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery("snapfeed", include=TASK_MODULES)
    app.conf.update(
        broker_url=str(settings.redis_url),
        broker_connection_retry_on_startup=True,
        broker_transport_options={
            "socket_connect_timeout": settings.job_enqueue_timeout_seconds,
            "socket_timeout": settings.job_enqueue_timeout_seconds,
        },
        # Fire-and-forget jobs: their outcome lives in logs and the database, not in Redis.
        task_ignore_result=True,
        task_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        # Acknowledge after the task finishes, so a crashed worker's job is redelivered
        # instead of lost. Tasks must therefore be idempotent.
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        # A hung provider call can't block a worker forever.
        task_soft_time_limit=120,
        task_time_limit=150,
        worker_hijack_root_logger=False,
    )
    return app


@setup_logging.connect
def _configure_worker_logging(**_kwargs: Any) -> None:
    """Workers log through the same structlog setup as the API."""
    configure_logging(get_settings())


celery_app = create_celery_app()
