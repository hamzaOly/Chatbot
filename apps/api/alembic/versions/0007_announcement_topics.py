"""Separate announcements, and those about exams, from the lessons.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_class_post_topic_values"), "class_post")
    op.create_check_constraint(
        op.f("ck_class_post_topic_values"), "class_post",
        "topic IN ('homework', 'lessons', 'exams', 'announcements')",
    )
    # Only a read sees the full text, so the next one finds the announcements about exams.
    op.execute("UPDATE class_post SET topic = 'announcements' WHERE kind = 'announcement' AND topic = 'lessons'")


def downgrade() -> None:
    op.execute("UPDATE class_post SET topic = 'lessons' WHERE topic IN ('exams', 'announcements')")
    op.drop_constraint(op.f("ck_class_post_topic_values"), "class_post")
    op.create_check_constraint(
        op.f("ck_class_post_topic_values"), "class_post", "topic IN ('homework', 'lessons')"
    )
