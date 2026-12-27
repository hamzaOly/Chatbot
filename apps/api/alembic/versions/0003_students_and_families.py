"""Create term, section, student, and family tables.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "term",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint("ends_on > starts_on", name=op.f("ck_term_date_order")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_term")),
        sa.UniqueConstraint("name", name=op.f("uq_term_name")),
    )
    op.create_index(
        "uq_term_current", "term", ["is_current"], unique=True, postgresql_where=sa.text("is_current")
    )
    op.create_table(
        "section",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("grade", sa.String(4), nullable=False),
        sa.Column("name", sa.String(20), nullable=False),
        sa.Column("name_key", sa.String(20), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_section")),
        sa.UniqueConstraint("grade", "name_key", name=op.f("uq_section_grade")),
    )
    op.create_table(
        "student",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("encrypted_name", sa.LargeBinary(), nullable=False),
        sa.Column("name_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["term_id"], ["term.id"], name=op.f("fk_student_term_id_term"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["section_id"], ["section.id"], name=op.f("fk_student_section_id_section")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_student")),
        sa.UniqueConstraint(
            "term_id", "name_hash", "section_id", name=op.f("uq_student_term_id")
        ),
    )
    op.create_table(
        "family",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("seats", sa.SmallInteger(), nullable=False),
        sa.Column("encrypted_label", sa.LargeBinary(), nullable=True),
        sa.Column("link_hash", sa.String(64), nullable=True),
        sa.Column("failed_attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.CheckConstraint("seats BETWEEN 1 AND 20", name=op.f("ck_family_seats_range")),
        sa.ForeignKeyConstraint(["term_id"], ["term.id"], name=op.f("fk_family_term_id_term")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_family")),
        sa.UniqueConstraint("link_hash", name=op.f("uq_family_link_hash")),
    )
    op.create_table(
        "family_member",
        sa.Column("family_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["family_id"], ["family.id"],
            name=op.f("fk_family_member_family_id_family"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"],
            name=op.f("fk_family_member_user_id_app_user"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("family_id", "user_id", name=op.f("pk_family_member")),
    )
    op.create_index(op.f("ix_family_member_user_id"), "family_member", ["user_id"])
    op.create_table(
        "family_child",
        sa.Column("family_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(
            ["family_id"], ["family.id"],
            name=op.f("fk_family_child_family_id_family"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["student.id"],
            name=op.f("fk_family_child_student_id_student"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("family_id", "student_id", name=op.f("pk_family_child")),
        sa.UniqueConstraint("student_id", name=op.f("uq_family_child_student_id")),
    )


def downgrade() -> None:
    op.drop_table("family_child")
    op.drop_index(op.f("ix_family_member_user_id"), table_name="family_member")
    op.drop_table("family_member")
    op.drop_table("family")
    op.drop_table("student")
    op.drop_table("section")
    op.drop_index("uq_term_current", table_name="term")
    op.drop_table("term")
