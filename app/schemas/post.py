import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from app.models.post import CAPTION_MAX_LENGTH, Post
from app.storage.base import MediaType


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


Caption = Annotated[
    Annotated[str, StringConstraints(max_length=CAPTION_MAX_LENGTH)] | None,
    BeforeValidator(_blank_to_none),
    Field(
        default=None,
        description="Optional. Whitespace is trimmed; blank captions are stored as null.",
        examples=["Sunset over the Pennines"],
    ),
]


class PostCreate(BaseModel):
    """Form fields sent alongside the uploaded file."""

    caption: Caption = None


class MediaRead(BaseModel):
    url: str
    type: MediaType
    format: str
    bytes: int
    width: int | None
    height: int | None
    duration_seconds: float | None = Field(description="Videos only.")


class AuthorRead(BaseModel):
    id: uuid.UUID
    display_name: str


class PostRead(BaseModel):
    id: uuid.UUID
    caption: str | None
    author: AuthorRead
    media: MediaRead
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, post: Post) -> "PostRead":
        return cls(
            id=post.id,
            caption=post.caption,
            author=AuthorRead(id=post.owner.id, display_name=post.owner.display_name),
            media=MediaRead(
                url=post.media_url,
                type=post.media_type,
                format=post.media_format,
                bytes=post.media_bytes,
                width=post.media_width,
                height=post.media_height,
                duration_seconds=post.media_duration_seconds,
            ),
            created_at=post.created_at,
            updated_at=post.updated_at,
        )
