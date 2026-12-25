"""Byte samples and model builders shared across tests."""

import uuid
from typing import Any

from app.models.post import Post
from app.models.user import User
from app.storage.base import MediaType

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
GIF = b"GIF89a" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
MOV = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 64
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"\x00" * 64


def build_user(**overrides: Any) -> User:
    values: dict[str, Any] = {
        "email": f"user-{uuid.uuid4().hex[:8]}@example.com",
        # Not a real hash: these users never log in.
        "password_hash": "$argon2id$v=19$m=8,t=1,p=1$c2FsdHNhbHQ$aGFzaA",
        "display_name": "Test User",
    }
    values.update(overrides)
    return User(**values)


def build_post(owner: User | None = None, **overrides: Any) -> Post:
    public_id = f"snapfeed/posts/{uuid.uuid4().hex}"
    values: dict[str, Any] = {
        "owner": owner or build_user(),
        "caption": "A post",
        "media_public_id": public_id,
        "media_url": f"https://res.cloudinary.test/image/upload/{public_id}.png",
        "media_type": MediaType.IMAGE,
        "media_format": "png",
        "media_bytes": 1024,
        "media_width": 10,
        "media_height": 10,
    }
    values.update(overrides)
    return Post(**values)
