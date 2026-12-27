"""Create the teachers of classes and the messages between families and teachers.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("class_invite", sa.Column("encrypted_teacher_name", sa.LargeBinary(), nullable=True))
    op.add_column("class_invite", sa.Column("encrypted_teacher_email", sa.LargeBinary(), nullable=True))
    op.add_column("class_invite", sa.Column("teacher_email_hash", sa.String(64), nullable=True))
    op.add_column("class_invite", sa.Column("teacher_user_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_class_invite_teacher_user_id_app_user"), "class_invite", "app_user",
        ["teacher_user_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(op.f("ix_class_invite_teacher_email_hash"), "class_invite", ["teacher_email_hash"])
    op.create_index(op.f("ix_class_invite_teacher_user_id"), "class_invite", ["teacher_user_id"])
    op.create_table(
        "conversation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("family_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(50), nullable=False),
        sa.Column("subject_key", sa.String(50), nullable=False),
        sa.ForeignKeyConstraint(
            ["family_id"], ["family.id"], name=op.f("fk_conversation_family_id_family"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["student.id"], name=op.f("fk_conversation_student_id_student"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation")),
        sa.UniqueConstraint(
            "family_id", "student_id", "subject_key", name=op.f("uq_conversation_family_id")
        ),
    )
    op.create_index(op.f("ix_conversation_student_id"), "conversation", ["student_id"])
    op.create_table(
        "message",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("sender_user_id", sa.Integer(), nullable=True),
        sa.Column("from_teacher", sa.Boolean(), nullable=False),
        sa.Column("encrypted_text", sa.LargeBinary(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversation.id"],
            name=op.f("fk_message_conversation_id_conversation"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sender_user_id"], ["app_user.id"], name=op.f("fk_message_sender_user_id_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message")),
    )
    op.create_index("ix_message_conversation_id", "message", ["conversation_id", "id"])
    op.create_index("ix_message_sender_user_id", "message", ["sender_user_id", "sent_at"])
    op.create_table(
        "conversation_read",
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("last_message_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversation.id"],
            name=op.f("fk_conversation_read_conversation_id_conversation"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_conversation_read_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("conversation_id", "user_id", name=op.f("pk_conversation_read")),
    )
    op.create_index(op.f("ix_conversation_read_user_id"), "conversation_read", ["user_id"])


def downgrade() -> None:
    op.drop_table("conversation_read")
    op.drop_table("message")
    op.drop_table("conversation")
    op.drop_index(op.f("ix_class_invite_teacher_user_id"), table_name="class_invite")
    op.drop_index(op.f("ix_class_invite_teacher_email_hash"), table_name="class_invite")
    op.drop_constraint(op.f("fk_class_invite_teacher_user_id_app_user"), "class_invite")
    for column in ("teacher_user_id", "teacher_email_hash", "encrypted_teacher_email", "encrypted_teacher_name"):
        op.drop_column("class_invite", column)
