"""Tables for linked reader accounts, pending OAuth sign-ins, and sync measurements."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint, DateTime, Integer, LargeBinary, SmallInteger, String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class ReaderAccount(Base):
    """One of the four school accounts that grant read access to Classroom."""

    __tablename__ = "reader_account"
    __table_args__ = (
        CheckConstraint("account_number BETWEEN 1 AND 4", name="account_number_range"),
        CheckConstraint("status IN ('linked', 'reconnect_required')", name="status_values"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_number: Mapped[int] = mapped_column(SmallInteger, unique=True)
    google_subject: Mapped[str] = mapped_column(String(255), unique=True)
    label: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(32))
    encrypted_refresh_token: Mapped[bytes] = mapped_column(LargeBinary)
    granted_scopes: Mapped[str] = mapped_column(Text)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"ReaderAccount(account_number={self.account_number!r}, status={self.status!r})"


class OAuthState(Base):
    """A one-time sign-in attempt waiting for Google's callback."""

    __tablename__ = "oauth_state"
    __table_args__ = (
        CheckConstraint("account_number BETWEEN 1 AND 4", name="account_number_range"),
    )

    # SHA-256 of the state value sent to Google. The raw state is never stored.
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_number: Mapped[int] = mapped_column(SmallInteger)
    # The PKCE verifier must be sent back to Google, so it is encrypted rather than hashed.
    encrypted_code_verifier: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"OAuthState(account_number={self.account_number!r}, expires_at={self.expires_at!r})"


class SyncRun(Base):
    """Counts and timing for one Classroom read. It never holds post text."""

    __tablename__ = "sync_run"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')", name="status_values"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    def __repr__(self) -> str:
        return f"SyncRun(id={self.id!r}, status={self.status!r})"
