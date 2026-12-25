import pytest
from structlog.testing import capture_logs

from app.core.exceptions import StorageError
from app.jobs.celery_app import celery_app
from app.jobs.media import tasks
from app.storage.unconfigured import UnconfiguredStorage
from tests.fakes import InMemoryMediaStorage


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch) -> InMemoryMediaStorage:
    fake = InMemoryMediaStorage()
    monkeypatch.setattr(tasks, "build_media_storage", lambda _settings: fake)
    return fake


def test_celery_is_configured_for_reliable_delivery() -> None:
    conf = celery_app.conf
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.task_ignore_result is True
    assert "media.delete" in celery_app.tasks


def test_delete_media_deletes_the_file(storage: InMemoryMediaStorage) -> None:
    result = tasks.delete_media.apply(args=("snapfeed/posts/abc", "image"))

    assert result.successful()
    assert storage.deleted == ["snapfeed/posts/abc"]


def test_delete_media_is_idempotent(storage: InMemoryMediaStorage) -> None:
    for _ in range(2):  # e.g. a redelivery after a worker crash
        assert tasks.delete_media.apply(args=("snapfeed/posts/abc", "video")).successful()

    assert storage.deleted == ["snapfeed/posts/abc"] * 2


def test_delete_media_retries_storage_errors_then_logs_orphan(
    storage: InMemoryMediaStorage,
) -> None:
    storage.fail_deletes = True

    with capture_logs() as logs:
        result = tasks.delete_media.apply(args=("snapfeed/posts/abc", "image"))

    assert result.failed()
    assert isinstance(result.result, StorageError)
    assert result.result is not None
    orphan = [e for e in logs if e["event"] == "orphaned_media"]
    assert orphan == [
        {
            "event": "orphaned_media",
            "log_level": "error",
            "public_id": "snapfeed/posts/abc",
            "attempt": tasks.MAX_RETRIES + 1,
            "reason": "retries_exhausted",
        }
    ]


def test_delete_media_does_not_retry_when_storage_is_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tasks, "build_media_storage", lambda _settings: UnconfiguredStorage())

    with capture_logs() as logs:
        result = tasks.delete_media.apply(args=("snapfeed/posts/abc", "image"))

    assert result.successful()
    assert [e["reason"] for e in logs if e["event"] == "orphaned_media"] == ["storage_unavailable"]
