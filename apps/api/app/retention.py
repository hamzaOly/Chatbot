"""Delete Classroom posts, student lists, families, messages, class links, accounts, and audit events when due."""

import argparse
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from sys import stdout
from typing import TextIO

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from .auth import AMMAN
from .db import make_engine, make_session_factory
from .models import AppUser, AuditEvent, ClassInvite, ClassPost, Conversation, Family, Student, Term


# The periods promised in docs/security/PRIVACY_POLICY_DRAFT.md. Change both together.
LIST_AFTER_TERM = timedelta(days=120)
ACCOUNT_AFTER_SIGN_IN = timedelta(days=365)
AUDIT_EVENT = timedelta(days=365)
BACKUP = timedelta(days=30)


class RetentionError(Exception):
    """The deletion was stopped. Nothing was deleted."""


@dataclass(frozen=True)
class Due:
    students: int
    families: int
    accounts: int
    audit_events: int
    class_links: int = 0
    class_posts: int = 0
    conversations: int = 0


@dataclass
class Retention:
    sessions: sessionmaker[Session]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def preview(self) -> Due:
        """Count what is due by deleting it and undoing the deletion."""
        with self.sessions() as session:
            due = self._delete(session)
            session.rollback()
        return due

    def delete(self, expected: Due) -> None:
        """Delete what is due. Stop if it is not what was shown."""
        with self.sessions.begin() as session:
            due = self._delete(session)
            if due != expected:
                raise RetentionError("The records changed in the meantime. Nothing was deleted. Run it again.")
            session.add(AuditEvent(action="apply_retention", details=asdict(due)))

    def _finished_terms(self, session: Session) -> list[int]:
        """Terms that ended too long ago, and earlier terms that every family has left."""
        limit = self.clock().astimezone(AMMAN).date() - LIST_AFTER_TERM
        terms = session.scalars(select(Term).order_by(Term.id).with_for_update()).all()
        current = next((term for term in terms if term.is_current), None)
        with_families = set(session.scalars(select(Family.term_id).distinct()))
        return [
            term.id for term in terms
            if term.ends_on < limit
            or (current is not None and term.starts_on < current.starts_on and term.id not in with_families)
        ]

    def _delete(self, session: Session) -> Due:
        now = self.clock()
        terms = self._finished_terms(session)
        # Locking first keeps a family that is moving to the new term at this moment.
        families = session.scalars(select(Family.id).where(Family.term_id.in_(terms)).with_for_update()).all()

        def remove(model, *conditions) -> int:
            return session.execute(
                delete(model).where(*conditions).execution_options(synchronize_session=False)
            ).rowcount

        # Posts are kept only for the running term. A class without them has not been read.
        ended = select(ClassInvite.id).join(Term, Term.id == ClassInvite.term_id).where(
            or_(~Term.is_current, Term.ends_on < now.astimezone(AMMAN).date()))
        posts = remove(ClassPost, ClassPost.class_invite_id.in_(ended))
        session.execute(
            update(ClassInvite).where(ClassInvite.id.in_(ended)).values(read_at=None)
            .execution_options(synchronize_session=False)
        )

        # Counted before the students are deleted, which would delete their conversations too.
        conversations = remove(
            Conversation, Conversation.student_id.in_(select(Student.id).where(Student.term_id.in_(terms))))

        # Members, confirmed children, enrollment progress, and sessions are deleted with their family, student, or account.
        return Due(
            families=remove(Family, Family.id.in_(families)),
            students=remove(Student, Student.term_id.in_(terms)),
            accounts=remove(
                AppUser,
                func.coalesce(AppUser.last_sign_in_at, AppUser.created_at) < now - ACCOUNT_AFTER_SIGN_IN,
            ),
            audit_events=remove(AuditEvent, AuditEvent.created_at < now - AUDIT_EVENT),
            class_links=remove(ClassInvite, ClassInvite.term_id.in_(terms)),
            class_posts=posts,
            conversations=conversations,
        )


def main(
    argv: Sequence[str] | None = None, output: TextIO = stdout, retention: Retention | None = None,
    ask: Callable[[str], str] = input,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="Show what is due and delete nothing.")
    deletion = commands.add_parser("delete", help="Show what is due and delete it after confirmation.")
    deletion.add_argument("--yes", action="store_true", help="Do not ask. For the nightly schedule.")
    args = parser.parse_args(argv)

    def say(text: str) -> None:
        print(text, file=output)

    retention = retention or Retention(make_session_factory(make_engine()))
    due = retention.preview()
    say(f"Due for deletion: {due.students} students, {due.families} families, "
        f"{due.accounts} accounts, {due.audit_events} audit events, "
        f"{due.class_links} class links, {due.class_posts} Classroom posts, "
        f"{due.conversations} conversations with teachers.")
    if args.command == "check" or not any(asdict(due).values()):
        say("Nothing was deleted.")
        return 0
    if not args.yes and ask("This cannot be undone. Type yes to delete: ").strip().lower() != "yes":
        say("Nothing was deleted.")
        return 1
    try:
        retention.delete(due)
    except RetentionError as error:
        say(str(error))
        return 1
    say("The records were deleted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
