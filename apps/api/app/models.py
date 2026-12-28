"""Tables for reader accounts, sync runs, users, sessions, families, classes, posts, messages, and the audit trail."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, SmallInteger,
    String, Text, UniqueConstraint, false, func, text,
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
        CheckConstraint("kind IN ('measurement', 'posts')", name="kind_values"),
        CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')", name="status_values"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), server_default=text("'measurement'"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    def __repr__(self) -> str:
        return f"SyncRun(id={self.id!r}, status={self.status!r})"


class AppUser(Base):
    """A parent, staff member, or administrator who signs in with Google."""

    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("role IN ('parent', 'staff', 'admin')", name="role_values"),
        CheckConstraint("status IN ('active', 'disabled')", name="status_values"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    google_subject: Mapped[str] = mapped_column(String(255), unique=True)
    role: Mapped[str] = mapped_column(String(16), server_default=text("'parent'"))
    status: Mapped[str] = mapped_column(String(16), server_default=text("'active'"))
    # Users are found by Google account ID, never by email, so both values stay encrypted.
    encrypted_email: Mapped[bytes] = mapped_column(LargeBinary)
    encrypted_name: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_sign_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"AppUser(id={self.id!r}, role={self.role!r}, status={self.status!r})"


class UserSession(Base):
    """The assistant's own session, issued after a verified Google sign-in."""

    __tablename__ = "user_session"
    __table_args__ = (
        CheckConstraint("client IN ('web', 'android')", name="client_values"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # SHA-256 of the session token. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    client: Mapped[str] = mapped_column(String(16))
    # The Google sign-in that created the session. Extensions never pass one year from it.
    signed_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"UserSession(id={self.id!r}, user_id={self.user_id!r}, expires_at={self.expires_at!r})"


class SignInNonce(Base):
    """A one-time value that binds a Google ID token to one sign-in attempt."""

    __tablename__ = "sign_in_nonce"

    nonce_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"SignInNonce(expires_at={self.expires_at!r})"


class AuditEvent(Base):
    """An administrative action. It records IDs and counts, never names or emails."""

    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Empty when the action came from a local command rather than a signed-in administrator.
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    target_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"AuditEvent(id={self.id!r}, action={self.action!r})"


class Term(Base):
    """A school term. At most one is current, and its end date ends family access."""

    __tablename__ = "term"
    __table_args__ = (
        CheckConstraint("ends_on > starts_on", name="date_order"),
        Index("uq_term_current", "is_current", unique=True, postgresql_where=text("is_current")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=false())


class Holiday(Base):
    """School days of a term without school. Fridays and Saturdays are always off and need no row."""

    __tablename__ = "holiday"
    __table_args__ = (CheckConstraint("ends_on >= starts_on", name="date_order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("term.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(50))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)


class Section(Base):
    """A grade and section, such as grade 5 section B. It is kept across terms."""

    __tablename__ = "section"
    __table_args__ = (UniqueConstraint("grade", "name_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grade: Mapped[str] = mapped_column(String(4))
    name: Mapped[str] = mapped_column(String(20))
    # The normalized name, so spelling variants of one section name stay one section.
    name_key: Mapped[str] = mapped_column(String(20))


class Student(Base):
    """One row of the term student list. The name is encrypted and found by its keyed hash."""

    __tablename__ = "student"
    # Two students may share a name in one term, but not in one section.
    __table_args__ = (UniqueConstraint("term_id", "name_hash", "section_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("term.id", ondelete="CASCADE"))
    section_id: Mapped[int] = mapped_column(ForeignKey("section.id"))
    encrypted_name: Mapped[bytes] = mapped_column(LargeBinary)
    name_hash: Mapped[str] = mapped_column(String(64))

    def __repr__(self) -> str:
        return f"Student(id={self.id!r}, section_id={self.section_id!r})"


class Family(Base):
    """A family invitation. It may have as many accounts as its seats plus two."""

    __tablename__ = "family"
    __table_args__ = (CheckConstraint("seats BETWEEN 1 AND 20", name="seats_range"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("term.id"))
    seats: Mapped[int] = mapped_column(SmallInteger)
    encrypted_label: Mapped[bytes | None] = mapped_column(LargeBinary)
    # SHA-256 of the link value. The value itself is never stored.
    link_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    failed_attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"Family(id={self.id!r}, seats={self.seats!r})"


class FamilyMember(Base):
    """A Google account that joined a family: the father, the mother, or the student."""

    __tablename__ = "family_member"

    family_id: Mapped[int] = mapped_column(ForeignKey("family.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FamilyChild(Base):
    """A verified child. A student belongs to at most one family."""

    __tablename__ = "family_child"

    family_id: Mapped[int] = mapped_column(ForeignKey("family.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("student.id", ondelete="CASCADE"), primary_key=True, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClassInvite(Base):
    """One subject's Classroom class for a section, with the two ways to join it."""

    __tablename__ = "class_invite"
    __table_args__ = (UniqueConstraint("term_id", "section_id", "subject_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    term_id: Mapped[int] = mapped_column(ForeignKey("term.id", ondelete="CASCADE"))
    section_id: Mapped[int] = mapped_column(ForeignKey("section.id"))
    subject: Mapped[str] = mapped_column(String(50))
    subject_key: Mapped[str] = mapped_column(String(50))
    # The order in the uploaded file, which is the order families follow.
    position: Mapped[int] = mapped_column(Integer)
    encrypted_link: Mapped[bytes] = mapped_column(LargeBinary)
    encrypted_code: Mapped[bytes] = mapped_column(LargeBinary)
    # When the last complete read of the class's posts started. Empty until the first one.
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The teacher that families may write to, as the class links file names them.
    encrypted_teacher_name: Mapped[bytes | None] = mapped_column(LargeBinary)
    encrypted_teacher_email: Mapped[bytes | None] = mapped_column(LargeBinary)
    teacher_email_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    # The account with that email. Empty until the teacher opens the app.
    teacher_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )

    def __repr__(self) -> str:
        return f"ClassInvite(id={self.id!r}, section_id={self.section_id!r})"


class ClassPost(Base):
    """A post published to a whole class. It keeps only what an answer shows."""

    __tablename__ = "class_post"
    __table_args__ = (
        CheckConstraint("kind IN ('announcement', 'coursework', 'material')", name="kind_values"),
        CheckConstraint("topic IN ('homework', 'lessons', 'exams', 'announcements')", name="topic_values"),
    )

    class_invite_id: Mapped[int] = mapped_column(
        ForeignKey("class_invite.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    # Google's ID, which is unique only within one course and kind.
    post_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    topic: Mapped[str] = mapped_column(String(16))
    title: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    # Decided when the post is first seen. A later edit does not move it to another day.
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    """What a family and the teacher of a child's subject wrote.

    It names the subject and not the class, so it continues when the teacher, the class link, or
    the child's section changes.
    """

    __tablename__ = "conversation"
    __table_args__ = (UniqueConstraint("family_id", "student_id", "subject_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("family.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(50))
    subject_key: Mapped[str] = mapped_column(String(50))

    def __repr__(self) -> str:
        return f"Conversation(id={self.id!r}, student_id={self.student_id!r})"


class Message(Base):
    """One message. It is never changed after it is sent."""

    __tablename__ = "message"
    __table_args__ = (
        Index("ix_message_conversation_id", "conversation_id", "id"),
        Index("ix_message_sender_user_id", "sender_user_id", "sent_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversation.id", ondelete="CASCADE"))
    # Empty after the account is deleted. The message stays for the other people in the conversation.
    sender_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id", ondelete="SET NULL"))
    from_teacher: Mapped[bool] = mapped_column(Boolean)
    encrypted_text: Mapped[bytes] = mapped_column(LargeBinary)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"Message(id={self.id!r}, conversation_id={self.conversation_id!r})"


class ConversationRead(Base):
    """The last message that one account has seen in a conversation."""

    __tablename__ = "conversation_read"

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversation.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    last_message_id: Mapped[int] = mapped_column(Integer)


class Enrollment(Base):
    """What the family answered about one class. It ends when the child leaves the family."""

    __tablename__ = "enrollment"
    __table_args__ = (CheckConstraint("status IN ('joined', 'skipped')", name="status_values"),)

    student_id: Mapped[int] = mapped_column(
        ForeignKey("family_child.student_id", ondelete="CASCADE"), primary_key=True
    )
    class_invite_id: Mapped[int] = mapped_column(
        ForeignKey("class_invite.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16))
