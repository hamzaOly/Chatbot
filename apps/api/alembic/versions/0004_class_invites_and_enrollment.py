"""Create class invite and enrollment progress tables.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "class_invite",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(50), nullable=False),
        sa.Column("subject_key", sa.String(50), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("encrypted_link", sa.LargeBinary(), nullable=False),
        sa.Column("encrypted_code", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["term_id"], ["term.id"], name=op.f("fk_class_invite_term_id_term"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["section.id"], name=op.f("fk_class_invite_section_id_section")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_class_invite")),
        sa.UniqueConstraint(
            "term_id", "section_id", "subject_key", name=op.f("uq_class_invite_term_id")
        ),
    )
    op.create_table(
        "enrollment",
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("class_invite_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.CheckConstraint("status IN ('joined', 'skipped')", name=op.f("ck_enrollment_status_values")),
        sa.ForeignKeyConstraint(
            ["student_id"], ["family_child.student_id"],
            name=op.f("fk_enrollment_student_id_family_child"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["class_invite_id"], ["class_invite.id"],
            name=op.f("fk_enrollment_class_invite_id_class_invite"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("student_id", "class_invite_id", name=op.f("pk_enrollment")),
    )


def downgrade() -> None:
    op.drop_table("enrollment")
    op.drop_table("class_invite")
