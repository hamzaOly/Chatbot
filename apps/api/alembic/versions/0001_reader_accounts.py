"""Create reader account, OAuth state, and sync run tables.

Revision ID: 0001
Revises:
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reader_account",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_number", sa.SmallInteger(), nullable=False),
        sa.Column("google_subject", sa.String(255), nullable=False),
        sa.Column("label", sa.String(100), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("encrypted_refresh_token", sa.LargeBinary(), nullable=False),
        sa.Column("granted_scopes", sa.Text(), nullable=False),
        sa.Column(
            "linked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "account_number BETWEEN 1 AND 4", name=op.f("ck_reader_account_account_number_range")
        ),
        sa.CheckConstraint(
            "status IN ('linked', 'reconnect_required')",
            name=op.f("ck_reader_account_status_values"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reader_account")),
        sa.UniqueConstraint("account_number", name=op.f("uq_reader_account_account_number")),
        sa.UniqueConstraint("google_subject", name=op.f("uq_reader_account_google_subject")),
    )
    op.create_table(
        "oauth_state",
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("account_number", sa.SmallInteger(), nullable=False),
        sa.Column("encrypted_code_verifier", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "account_number BETWEEN 1 AND 4", name=op.f("ck_oauth_state_account_number_range")
        ),
        sa.PrimaryKeyConstraint("state_hash", name=op.f("pk_oauth_state")),
    )
    op.create_table(
        "sync_run",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "counts",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')",
            name=op.f("ck_sync_run_status_values"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_run")),
    )


def downgrade() -> None:
    op.drop_table("sync_run")
    op.drop_table("oauth_state")
    op.drop_table("reader_account")
