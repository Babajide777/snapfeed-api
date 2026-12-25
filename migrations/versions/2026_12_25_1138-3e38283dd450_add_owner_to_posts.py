"""add owner to posts

Every post now belongs to a user. Posts created before accounts existed have no
owner, so the upgrade refuses to run while any exist, rather than assigning them to
someone or deleting them silently. Locally, clear them with `DELETE FROM posts;`
and run the upgrade again.

Revision ID: 3e38283dd450
Revises: 83789df554e6
Create Date: 2026-12-25 11:38:11.366567+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3e38283dd450"
down_revision: str | Sequence[str] | None = "83789df554e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM posts)")).scalar():
        raise RuntimeError(
            "posts has rows without an owner. Clear them first (locally: DELETE FROM posts;), "
            "then run the upgrade again."
        )
    op.add_column("posts", sa.Column("owner_id", sa.Uuid(), nullable=False))
    op.create_index(op.f("ix_posts_owner_id"), "posts", ["owner_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_posts_owner_id_users"),
        "posts",
        "users",
        ["owner_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_posts_owner_id_users"), "posts", type_="foreignkey")
    op.drop_index(op.f("ix_posts_owner_id"), table_name="posts")
    op.drop_column("posts", "owner_id")
