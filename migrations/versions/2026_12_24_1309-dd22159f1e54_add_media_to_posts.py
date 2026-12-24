"""add media to posts

Every post becomes a media post, and captions become optional.

Posts created before this revision have no media, so the upgrade refuses to run while
any exist, rather than inventing values or deleting rows silently. Locally, clear them
with `DELETE FROM posts;` (or `docker compose down -v`) and run the upgrade again.

Revision ID: dd22159f1e54
Revises: bc85c007b2ec
Create Date: 2026-12-24 13:09:45.419438+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "dd22159f1e54"
down_revision: str | Sequence[str] | None = "bc85c007b2ec"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _refuse_if(sql: str, message: str) -> None:
    if op.get_bind().execute(sa.text(sql)).scalar():
        raise RuntimeError(message)


def upgrade() -> None:
    _refuse_if(
        "SELECT EXISTS (SELECT 1 FROM posts)",
        "posts has rows without media. Clear them first (locally: DELETE FROM posts;), "
        "then run the upgrade again.",
    )

    op.add_column("posts", sa.Column("media_public_id", sa.String(length=255), nullable=False))
    op.add_column("posts", sa.Column("media_url", sa.String(length=2048), nullable=False))
    op.add_column(
        "posts",
        sa.Column(
            "media_type",
            sa.Enum(
                "image",
                "video",
                name="media_type",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
    )
    op.add_column("posts", sa.Column("media_format", sa.String(length=16), nullable=False))
    op.add_column("posts", sa.Column("media_bytes", sa.BigInteger(), nullable=False))
    op.add_column("posts", sa.Column("media_width", sa.Integer(), nullable=True))
    op.add_column("posts", sa.Column("media_height", sa.Integer(), nullable=True))
    op.add_column("posts", sa.Column("media_duration_seconds", sa.Float(), nullable=True))
    op.create_unique_constraint(op.f("uq_posts_media_public_id"), "posts", ["media_public_id"])
    op.create_check_constraint(op.f("ck_posts_media_bytes_positive"), "posts", "media_bytes > 0")

    op.alter_column("posts", "caption", existing_type=sa.String(length=2200), nullable=True)
    op.drop_constraint(op.f("ck_posts_caption_not_blank"), "posts", type_="check")
    op.create_check_constraint(
        op.f("ck_posts_caption_null_or_not_blank"),
        "posts",
        "caption IS NULL OR length(trim(caption)) > 0",
    )


def downgrade() -> None:
    _refuse_if(
        "SELECT EXISTS (SELECT 1 FROM posts WHERE caption IS NULL)",
        "posts has rows without a caption, which the previous schema can't hold.",
    )

    op.drop_constraint(op.f("ck_posts_caption_null_or_not_blank"), "posts", type_="check")
    op.create_check_constraint(
        op.f("ck_posts_caption_not_blank"), "posts", "length(trim(caption)) > 0"
    )
    op.alter_column("posts", "caption", existing_type=sa.String(length=2200), nullable=False)

    op.drop_constraint(op.f("ck_posts_media_bytes_positive"), "posts", type_="check")
    op.drop_constraint(op.f("uq_posts_media_public_id"), "posts", type_="unique")
    for column in (
        "media_duration_seconds",
        "media_height",
        "media_width",
        "media_bytes",
        "media_format",
        "media_type",  # also drops its CHECK constraint
        "media_url",
        "media_public_id",
    ):
        op.drop_column("posts", column)
