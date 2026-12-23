"""Opaque keyset cursors for newest-first feeds.

A cursor encodes the (created_at, id) of the last item on a page. Keyset pagination
stays fast at any depth and never skips or repeats rows when new posts arrive,
unlike LIMIT/OFFSET.
"""

import base64
import binascii
import uuid
from datetime import datetime

from app.core.exceptions import AppError

Cursor = tuple[datetime, uuid.UUID]


class InvalidCursorError(AppError):
    code = "invalid_cursor"

    def __init__(self) -> None:
        super().__init__("The pagination cursor is invalid.")


def encode_cursor(created_at: datetime, item_id: uuid.UUID) -> str:
    raw = f"{created_at.isoformat()}|{item_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> Cursor:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        created_raw, id_raw = base64.urlsafe_b64decode(padded).decode().split("|")
        created_at = datetime.fromisoformat(created_raw)
        item_id = uuid.UUID(id_raw)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursorError from exc
    if created_at.tzinfo is None:
        raise InvalidCursorError
    return created_at, item_id
