"""Create the stored Classroom posts.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Every earlier run was a measurement.
    op.add_column(
        "sync_run", sa.Column("kind", sa.String(16), server_default=sa.text("'measurement'"), nullable=False)
    )
    op.create_check_constraint(op.f("ck_sync_run_kind_values"), "sync_run", "kind IN ('measurement', 'posts')")
    op.add_column("class_invite", sa.Column("read_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "class_post",
        sa.Column("class_invite_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("post_id", sa.String(64), nullable=False),
        sa.Column("topic", sa.String(16), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('announcement', 'coursework', 'material')", name=op.f("ck_class_post_kind_values")
        ),
        sa.CheckConstraint("topic IN ('homework', 'lessons')", name=op.f("ck_class_post_topic_values")),
        sa.ForeignKeyConstraint(
            ["class_invite_id"], ["class_invite.id"],
            name=op.f("fk_class_post_class_invite_id_class_invite"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("class_invite_id", "kind", "post_id", name=op.f("pk_class_post")),
    )


def downgrade() -> None:
    op.drop_table("class_post")
    op.drop_column("class_invite", "read_at")
    op.drop_constraint(op.f("ck_sync_run_kind_values"), "sync_run")
    op.drop_column("sync_run", "kind")
