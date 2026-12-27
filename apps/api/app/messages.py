"""Messages between a family and the teachers of its children.

The class links file names each class's teacher by email. A conversation belongs to a family, a
child, and a subject. Its teacher is looked up on every request, so a new teacher continues the
conversation, and the earlier one no longer sees it.
"""

from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import NO_STORE, Auth, SignedInUser
from .crypto import DecryptionError
from .families import Families, search_words
from .models import (
    AppUser, AuditEvent, ClassInvite, Conversation, ConversationRead, FamilyChild, Message, Section, Student, Term,
)
from .names import normalize


# Families stay signed in for 120 days. Other families' messages need a more recent sign-in.
TEACHER_SIGN_IN = timedelta(days=30)
MAX_MESSAGE_LENGTH = 2000
MAX_SHOWN_MESSAGES = 300
MAX_PREVIEW_LENGTH = 100
MAX_FOUND_CONVERSATIONS = 20
# Messages that one account may send within an hour. A teacher answers many families.
FAMILY_HOURLY_LIMIT = 30
TEACHER_HOURLY_LIMIT = 300


class MessageError(Exception):
    """The message was not sent. The text contains no names."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MessageStatus:
    """What the page shows beside its buttons."""

    teaches: bool
    unread_as_teacher: int
    unread_by_child: dict[str, int]


@dataclass(frozen=True)
class SubjectTeacher:
    class_id: int
    subject: str
    teacher: str = field(repr=False)
    # The teacher has opened the app, so a message reaches them.
    active: bool
    started: bool
    unread: int


@dataclass(frozen=True)
class MessageInfo:
    message_id: int
    from_teacher: bool
    mine: bool
    # Empty when the account has no name or was deleted.
    sender: str | None = field(repr=False)
    text: str = field(repr=False)
    sent_at: datetime


@dataclass(frozen=True)
class ConversationInfo:
    student: str = field(repr=False)
    grade: str
    section: str
    subject: str
    teacher: str = field(repr=False)
    can_write: bool
    messages: list[MessageInfo]
    # Only the latest messages are returned.
    older_hidden: bool


@dataclass(frozen=True)
class InboxItem:
    conversation_id: int
    student: str = field(repr=False)
    grade: str
    section: str
    subject: str
    unread: int
    last_text: str = field(repr=False)
    last_from_teacher: bool
    last_at: datetime


@dataclass(frozen=True)
class StoredConversation:
    """What the administrator sees before opening a conversation."""

    conversation_id: int
    student: str = field(repr=False)
    grade: str
    section: str
    subject: str
    teacher: str = field(repr=False)
    messages: int
    last_at: datetime
    # The first message that the teacher has not answered yet. Empty when the teacher wrote last.
    waiting_since: datetime | None


@dataclass(frozen=True)
class FoundConversations:
    total: int
    waiting: int
    conversations: list[StoredConversation]
    more: bool


@dataclass(frozen=True)
class Messages:
    families: Families

    # Access. Every answer to a family starts from _subjects, and every answer to a teacher from _taught.

    def _subjects(self, user_id: int) -> Select:
        """The classes of the user's children that have a teacher or a conversation.

        A class that the user teaches is left out, because nobody writes to themselves.
        """
        return (
            self.families.access(user_id)
            .join(ClassInvite, and_(
                ClassInvite.term_id == Student.term_id, ClassInvite.section_id == Student.section_id))
            .outerjoin(Conversation, and_(
                Conversation.family_id == FamilyChild.family_id, Conversation.student_id == Student.id,
                Conversation.subject_key == ClassInvite.subject_key))
            .where(
                or_(ClassInvite.teacher_email_hash.is_not(None), Conversation.id.is_not(None)),
                ClassInvite.teacher_user_id.is_distinct_from(user_id),
            )
            .add_columns(ClassInvite, Conversation)
            .order_by(ClassInvite.position, ClassInvite.id)
        )

    def _with_class(self) -> Select:
        """The current term's conversations with their student, section, and class, if the subject still has one."""
        return (
            select(Conversation, Student, Section, ClassInvite)
            .join(Student, Student.id == Conversation.student_id)
            .join(Section, Section.id == Student.section_id)
            .join(Term, Term.id == Student.term_id)
            .outerjoin(ClassInvite, and_(
                ClassInvite.term_id == Student.term_id, ClassInvite.section_id == Student.section_id,
                ClassInvite.subject_key == Conversation.subject_key))
            .where(Term.is_current)
        )

    def _taught(self, user_id: int) -> Select:
        """Conversations of the classes that the user teaches now, while the child is in that family."""
        return (
            self._with_class()
            .join(FamilyChild, and_(
                FamilyChild.family_id == Conversation.family_id, FamilyChild.student_id == Student.id))
            .where(ClassInvite.teacher_user_id == user_id, *self.families.running_term())
        )

    def _claim(self, session: Session, user_id: int) -> bool:
        """Connect the account to the classes that name its verified email. True when it teaches now."""
        account = session.get(AppUser, user_id)
        email = self._text(account.encrypted_email) if account else ""
        if email:
            claimed = session.execute(
                update(ClassInvite).where(
                    ClassInvite.teacher_email_hash == self.families.names.email_hash(email),
                    ClassInvite.teacher_user_id.is_distinct_from(user_id),
                ).values(teacher_user_id=user_id)
            ).rowcount
            if claimed:
                session.add(AuditEvent(actor_user_id=user_id, action="join_classes", details={"classes": claimed}))
        return session.scalar(
            select(ClassInvite.id).join(Term, Term.id == ClassInvite.term_id)
            .where(ClassInvite.teacher_user_id == user_id, *self.families.running_term()).limit(1)
        ) is not None

    # Reading

    def _text(self, encrypted: bytes | None) -> str:
        """A stored name or email, or nothing when it is missing or cannot be read."""
        try:
            return self.families.cipher.decrypt(encrypted).value if encrypted else ""
        except DecryptionError:
            return ""

    def _unread(
        self, session: Session, user_id: int, conversations: Collection[int], *, from_teacher: bool,
    ) -> dict[int, int]:
        """The number of messages from the other side that this account has not opened yet."""
        return dict(session.execute(
            select(Message.conversation_id, func.count())
            .outerjoin(ConversationRead, and_(
                ConversationRead.conversation_id == Message.conversation_id, ConversationRead.user_id == user_id))
            .where(
                Message.conversation_id.in_(conversations), Message.from_teacher.is_(from_teacher),
                Message.id > func.coalesce(ConversationRead.last_message_id, 0),
            )
            .group_by(Message.conversation_id)
        ).all()) if conversations else {}

    def _show(
        self, session: Session, student: Student, invite: ClassInvite | None, conversation: Conversation | None,
        reader_id: int | None, *, can_write: bool,
    ) -> ConversationInfo:
        """The latest messages, which the reader has then seen. An administrator's review leaves no such mark."""
        rows = session.execute(
            select(Message, AppUser.encrypted_name)
            .outerjoin(AppUser, AppUser.id == Message.sender_user_id)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.id.desc()).limit(MAX_SHOWN_MESSAGES + 1)
        ).all() if conversation is not None else []
        if rows and reader_id is not None:
            self._mark_seen(session, conversation.id, reader_id, rows[0].Message.id)

        # Accounts appear with their Google name, and the current teacher with the name the school gave.
        accounts = {message.sender_user_id: encrypted_name for message, encrypted_name in rows}
        names = {user_id: self._text(encrypted_name) or None for user_id, encrypted_name in accounts.items()}
        teacher = self._text(invite.encrypted_teacher_name) if invite else ""
        teachers = {**names, invite.teacher_user_id: teacher} if teacher and invite.teacher_user_id else names
        section = session.get(Section, student.section_id)
        return ConversationInfo(
            self._text(student.encrypted_name), section.grade, section.name,
            invite.subject if invite else conversation.subject, teacher, can_write,
            [
                MessageInfo(
                    message.id, message.from_teacher,
                    reader_id is not None and message.sender_user_id == reader_id,
                    (teachers if message.from_teacher else names)[message.sender_user_id],
                    self._text(message.encrypted_text), message.sent_at,
                )
                for message, _ in reversed(rows[:MAX_SHOWN_MESSAGES])
            ],
            len(rows) > MAX_SHOWN_MESSAGES,
        )

    def _mark_seen(self, session: Session, conversation_id: int, user_id: int, message_id: int) -> None:
        seen = session.get(ConversationRead, (conversation_id, user_id))
        if seen is not None and seen.last_message_id >= message_id:
            return  # An open conversation is read again every few seconds.
        session.execute(
            insert(ConversationRead)
            .values(conversation_id=conversation_id, user_id=user_id, last_message_id=message_id)
            .on_conflict_do_update(
                index_elements=[ConversationRead.conversation_id, ConversationRead.user_id],
                set_={"last_message_id": func.greatest(ConversationRead.last_message_id, message_id)},
            )
        )

    def status(self, user_id: int) -> MessageStatus:
        with self.families.sessions.begin() as session:
            teaches = self._claim(session, user_id)
            taught = session.scalars(self._taught(user_id).with_only_columns(Conversation.id)).all() if teaches else []
            children = {
                row.Conversation.id: str(row.Student.id)
                for row in session.execute(self._subjects(user_id)) if row.Conversation is not None
            }
            by_child: Counter[str] = Counter()
            for conversation_id, count in self._unread(session, user_id, children, from_teacher=True).items():
                by_child[children[conversation_id]] += count
            unread = self._unread(session, user_id, taught, from_teacher=False)
            return MessageStatus(teaches, sum(unread.values()), dict(by_child))

    # The family's side

    def teachers(self, user_id: int, child_id: int) -> list[SubjectTeacher] | None:
        """The teachers of a child's subjects, or None when the child is not the user's."""
        with self.families.sessions() as session:
            if session.execute(self.families.access(user_id).where(Student.id == child_id)).first() is None:
                return None
            rows = session.execute(self._subjects(user_id).where(Student.id == child_id)).all()
            unread = self._unread(
                session, user_id, [row.Conversation.id for row in rows if row.Conversation], from_teacher=True)
            return [
                SubjectTeacher(
                    row.ClassInvite.id, row.ClassInvite.subject, self._text(row.ClassInvite.encrypted_teacher_name),
                    row.ClassInvite.teacher_user_id is not None, row.Conversation is not None,
                    unread.get(row.Conversation.id, 0) if row.Conversation else 0,
                )
                for row in rows
            ]

    def _subject(self, session: Session, user_id: int, child_id: int, class_id: int) -> Any:
        return session.execute(
            self._subjects(user_id).where(Student.id == child_id, ClassInvite.id == class_id)
        ).first()

    def read_as_family(self, user_id: int, child_id: int, class_id: int) -> ConversationInfo | None:
        with self.families.sessions.begin() as session:
            found = self._subject(session, user_id, child_id, class_id)
            if found is None:
                return None
            student, _, invite, conversation = found
            return self._show(
                session, student, invite, conversation, user_id, can_write=invite.teacher_user_id is not None)

    def write_as_family(self, user_id: int, child_id: int, class_id: int, text: str) -> ConversationInfo | None:
        """Send a message to a subject's teacher. The first one starts the conversation."""
        with self.families.sessions.begin() as session:
            found = self._subject(session, user_id, child_id, class_id)
            if found is None:
                return None
            student, family_id, invite, conversation = found
            if invite.teacher_user_id is None:
                raise MessageError("teacher_inactive")
            if conversation is None:
                key = {"family_id": family_id, "student_id": student.id, "subject_key": invite.subject_key}
                # The other parent may send the first message at the same moment.
                session.execute(insert(Conversation).values(subject=invite.subject, **key).on_conflict_do_nothing())
                conversation = session.scalar(select(Conversation).filter_by(**key))
            self._add(session, conversation, user_id, text, from_teacher=False)
            return self._show(session, student, invite, conversation, user_id, can_write=True)

    def _add(
        self, session: Session, conversation: Conversation, user_id: int, text: str, *, from_teacher: bool,
    ) -> None:
        # With the lock, a message never becomes visible after one with a higher number.
        session.execute(select(Conversation.id).where(Conversation.id == conversation.id).with_for_update())
        now = self.families.clock()
        sent = session.scalar(
            select(func.count()).select_from(Message).where(
                Message.sender_user_id == user_id, Message.from_teacher.is_(from_teacher),
                Message.sent_at > now - timedelta(hours=1),
            )
        )
        if sent >= (TEACHER_HOURLY_LIMIT if from_teacher else FAMILY_HOURLY_LIMIT):
            raise MessageError("too_many_messages")
        session.add(Message(
            conversation_id=conversation.id, sender_user_id=user_id, from_teacher=from_teacher,
            encrypted_text=self.families.cipher.encrypt(text), sent_at=now,
        ))
        session.flush()

    # The teacher's side

    def inbox(self, user_id: int) -> list[InboxItem]:
        """The teacher's conversations. Those with new messages come first, then the latest."""
        with self.families.sessions() as session:
            rows = session.execute(self._taught(user_id)).all()
            ids = [row.Conversation.id for row in rows]
            unread = self._unread(session, user_id, ids, from_teacher=False)
            latest = {
                message.conversation_id: message
                for message in session.scalars(
                    select(Message).where(Message.conversation_id.in_(ids)).distinct(Message.conversation_id)
                    .order_by(Message.conversation_id, Message.id.desc())
                )
            }
        items = [
            InboxItem(
                conversation.id, self._text(student.encrypted_name), section.grade, section.name, invite.subject,
                unread.get(conversation.id, 0), self._text(latest[conversation.id].encrypted_text)[:MAX_PREVIEW_LENGTH],
                latest[conversation.id].from_teacher, latest[conversation.id].sent_at,
            )
            for conversation, student, section, invite in rows if conversation.id in latest
        ]
        return sorted(items, key=lambda item: (item.unread > 0, item.last_at), reverse=True)

    def read_as_teacher(self, user_id: int, conversation_id: int) -> ConversationInfo | None:
        with self.families.sessions.begin() as session:
            found = session.execute(self._taught(user_id).where(Conversation.id == conversation_id)).first()
            if found is None:
                return None
            conversation, student, _, invite = found
            return self._show(session, student, invite, conversation, user_id, can_write=True)

    def write_as_teacher(self, user_id: int, conversation_id: int, text: str) -> ConversationInfo | None:
        with self.families.sessions.begin() as session:
            found = session.execute(self._taught(user_id).where(Conversation.id == conversation_id)).first()
            if found is None:
                return None
            conversation, student, _, invite = found
            self._add(session, conversation, user_id, text, from_teacher=True)
            return self._show(session, student, invite, conversation, user_id, can_write=True)

    # Administration

    def find(self, name: str = "") -> FoundConversations:
        """Conversations without their content. The one that has waited longest for an answer comes first."""
        totals = (
            select(
                Message.conversation_id, func.count().label("messages"), func.max(Message.sent_at).label("last_at"),
                func.max(Message.id).filter(Message.from_teacher).label("answer_id"),
            )
            .group_by(Message.conversation_id).subquery()
        )
        unanswered = select(func.min(Message.sent_at)).where(
            Message.conversation_id == Conversation.id, Message.id > func.coalesce(totals.c.answer_id, 0))
        with self.families.sessions() as session:
            rows = session.execute(
                self._with_class().join(totals, totals.c.conversation_id == Conversation.id)
                .add_columns(totals.c.messages, totals.c.last_at, unanswered.scalar_subquery().label("waiting_since"))
            ).all()
        waiting = sorted((row for row in rows if row.waiting_since), key=lambda row: row.waiting_since)
        answered = sorted((row for row in rows if not row.waiting_since), key=lambda row: row.last_at, reverse=True)
        words, found = search_words(name), []
        for conversation, student, section, invite, *numbers in [*waiting, *answered]:
            if len(found) > MAX_FOUND_CONVERSATIONS or (name.strip() and not words):
                break
            student_name = self._text(student.encrypted_name)
            if all(word in normalize(student_name) for word in words):
                teacher = self._text(invite.encrypted_teacher_name) if invite else ""
                found.append(StoredConversation(
                    conversation.id, student_name, section.grade, section.name, conversation.subject, teacher,
                    *numbers,
                ))
        return FoundConversations(
            len(rows), len(waiting), found[:MAX_FOUND_CONVERSATIONS], len(found) > MAX_FOUND_CONVERSATIONS)

    def review(self, conversation_id: int, admin_id: int) -> ConversationInfo | None:
        """Show a conversation to the administrator. Every opening is recorded."""
        with self.families.sessions.begin() as session:
            found = session.execute(self._with_class().where(Conversation.id == conversation_id)).first()
            if found is None:
                return None
            conversation, student, _, invite = found
            session.add(AuditEvent(
                actor_user_id=admin_id, action="open_conversation", details={"conversation_id": conversation_id}))
            return self._show(session, student, invite, conversation, None, can_write=False)


class MessageRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_LENGTH)]


RowId = Annotated[int, Path(ge=1, le=2**31 - 1)]


def messages_router(messages: Messages, auth: Auth) -> APIRouter:
    def no_store(response: Response) -> None:
        response.headers.update(NO_STORE)

    router = APIRouter(include_in_schema=False, dependencies=[Depends(no_store)])
    User = Annotated[SignedInUser, Depends(auth.current_user)]

    def recent_teacher(user: User) -> SignedInUser:
        if auth.clock() - user.signed_in_at > TEACHER_SIGN_IN:
            raise HTTPException(status_code=403, detail={"code": "sign_in_again"}, headers=NO_STORE)
        return user

    Teacher = Annotated[SignedInUser, Depends(recent_teacher)]

    def reply(work, *values) -> Any:
        """Run one request. A child, class, or conversation of someone else looks like a missing one."""
        try:
            found = work(*values)
        except MessageError as error:
            raise HTTPException(status_code=409, detail={"code": error.code}, headers=NO_STORE) from None
        except IntegrityError:  # The child or the family was removed at the same moment.
            found = None
        if found is None:
            raise HTTPException(status_code=404, detail="Conversation not found.", headers=NO_STORE)
        return found

    @router.get("/messages/status")
    def status(user: User) -> MessageStatus:
        return messages.status(user.user_id)

    @router.get("/children/{child_id}/teachers")
    def teachers(child_id: RowId, user: User) -> list[SubjectTeacher]:
        return reply(messages.teachers, user.user_id, child_id)

    @router.get("/children/{child_id}/teachers/{class_id}/messages")
    def read_as_family(child_id: RowId, class_id: RowId, user: User) -> ConversationInfo:
        return reply(messages.read_as_family, user.user_id, child_id, class_id)

    @router.post("/children/{child_id}/teachers/{class_id}/messages")
    def write_as_family(child_id: RowId, class_id: RowId, body: MessageRequest, user: User) -> ConversationInfo:
        return reply(messages.write_as_family, user.user_id, child_id, class_id, body.text)

    @router.get("/teacher/conversations")
    def inbox(user: Teacher) -> list[InboxItem]:
        return messages.inbox(user.user_id)

    @router.get("/teacher/conversations/{conversation_id}")
    def read_as_teacher(conversation_id: RowId, user: Teacher) -> ConversationInfo:
        return reply(messages.read_as_teacher, user.user_id, conversation_id)

    @router.post("/teacher/conversations/{conversation_id}")
    def write_as_teacher(conversation_id: RowId, body: MessageRequest, user: Teacher) -> ConversationInfo:
        return reply(messages.write_as_teacher, user.user_id, conversation_id, body.text)

    return router
