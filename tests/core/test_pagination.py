import base64
import uuid
from datetime import UTC, datetime

import pytest

from app.core.pagination import InvalidCursorError, decode_cursor, encode_cursor


def test_cursor_round_trips() -> None:
    created_at = datetime(2026, 12, 22, 16, 0, tzinfo=UTC)
    item_id = uuid.uuid4()

    assert decode_cursor(encode_cursor(created_at, item_id)) == (created_at, item_id)


def _b64(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "%%%not-base64%%%",
        _b64("no-separator"),
        _b64("not-a-date|" + str(uuid.uuid4())),
        _b64("2026-12-22T16:00:00+00:00|not-a-uuid"),
        _b64("2026-12-22T16:00:00|" + str(uuid.uuid4())),  # naive datetime
        base64.urlsafe_b64encode(b"\xff\xfe").decode(),  # not UTF-8
    ],
)
def test_rejects_malformed_cursors(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor)
