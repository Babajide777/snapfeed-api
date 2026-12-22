from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

CAPTION_MAX_LENGTH = 2200


class Post(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "posts"

    caption: Mapped[str] = mapped_column(String(CAPTION_MAX_LENGTH), nullable=False)

    __table_args__ = (
        CheckConstraint("length(trim(caption)) > 0", name="caption_not_blank"),
        # Serves the newest-first feed and its keyset pagination.
        Index("ix_posts_created_at_id", "created_at", "id"),
    )
