import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.user import User
from app.storage.base import MediaType

CAPTION_MAX_LENGTH = 2200


class Post(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "posts"

    # RESTRICT, not CASCADE: a database cascade would skip the media cleanup that the
    # service runs, so deleting an account must delete its posts through the app.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # Always loaded with the post (one join), so responses can show the author.
    owner: Mapped[User] = relationship(lazy="joined", innerjoin=True)

    caption: Mapped[str | None] = mapped_column(String(CAPTION_MAX_LENGTH))

    # Every post is a media post. The public ID is what storage needs to delete the file.
    media_public_id: Mapped[str] = mapped_column(String(255), unique=True)
    media_url: Mapped[str] = mapped_column(String(2048))
    media_type: Mapped[MediaType] = mapped_column(
        # VARCHAR + CHECK rather than a native Postgres ENUM, which is painful to alter.
        Enum(
            MediaType,
            name="media_type",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    media_format: Mapped[str] = mapped_column(String(16))
    media_bytes: Mapped[int] = mapped_column(BigInteger)
    media_width: Mapped[int | None] = mapped_column(Integer)
    media_height: Mapped[int | None] = mapped_column(Integer)
    media_duration_seconds: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (
        CheckConstraint(
            "caption IS NULL OR length(trim(caption)) > 0", name="caption_null_or_not_blank"
        ),
        CheckConstraint("media_bytes > 0", name="media_bytes_positive"),
        # Serves the newest-first feed and its keyset pagination.
        Index("ix_posts_created_at_id", "created_at", "id"),
    )
