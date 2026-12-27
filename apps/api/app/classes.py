"""Class invite links, codes, and teachers: the Excel import, and guided enrollment for a family's children."""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Literal
from urllib.parse import parse_qs, unquote, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import NO_STORE, Auth, SignedInUser
from .families import Families
from .models import AuditEvent, ClassInvite, ClassPost, Enrollment, FamilyChild, Section, Student, Term
from .names import normalize, normalize_section
from .posts import last_due_read
from .student_list import (
    MAX_SECTION_LENGTH, RowProblem, StudentListError, cell_text, check_rows, parse_class, parse_grade, section_order,
)


MAX_SUBJECT_LENGTH = 50
MAX_LINK_LENGTH = 300
MAX_TEACHER_LENGTH = 100
MAX_EMAIL_LENGTH = 254
CODE = re.compile(r"[a-z0-9]{5,12}")
EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class ListedClass:
    grade: str
    section: str
    subject: str
    link: str = field(repr=False)
    code: str = field(repr=False)
    # Both are empty when the file gives no email for the class.
    teacher: str = field(default="", repr=False)
    teacher_email: str = field(default="", repr=False)

    @property
    def section_key(self) -> tuple[str, str]:
        return self.grade, normalize_section(self.section)

    @property
    def key(self) -> tuple[str, str, str]:
        return *self.section_key, normalize(self.subject)


@dataclass(frozen=True)
class CheckedClasses:
    classes: list[ListedClass]
    problems: list[RowProblem]

    @property
    def without_teacher(self) -> int | None:
        """Classes without a teacher's email, or nothing when the file has no emails at all."""
        missing = sum(not item.teacher_email for item in self.classes)
        return None if missing == len(self.classes) else missing


@dataclass(frozen=True)
class ClassChanges:
    added: int
    updated: int
    unchanged: int
    removed: int


@dataclass(frozen=True)
class ClassInfo:
    class_id: int
    grade: str
    section: str
    subject: str
    joined: int
    skipped_families: list[int]
    # Its posts were not read at the latest scheduled time.
    outdated: bool
    teacher: str = field(repr=False)
    teacher_email: str = field(repr=False)
    # The teacher has opened the app, so families can write to them.
    teacher_active: bool


@dataclass(frozen=True)
class ChildClass:
    class_id: int
    subject: str
    status: str | None
    link: str = field(repr=False)
    code: str = field(repr=False)


def course_key(link: str) -> str:
    """The part of a class link that names the course. It stays when only the class code changes."""
    return unquote(urlsplit(link).path.removeprefix("/c/").partition("/")[0]).rstrip("=")


def _link_problem(link: str, code: str) -> str | None:
    try:
        url = urlsplit(link)
        valid = (
            url.scheme == "https" and url.netloc == "classroom.google.com"
            and url.path.startswith("/c/") and bool(course_key(link)) and len(link) <= MAX_LINK_LENGTH
        )
    except ValueError:
        valid = False
    if not valid:
        return "link_invalid"
    # Classroom puts the class code in its invite links. A different one is a copying mistake.
    in_link = parse_qs(url.query).get("cjc")
    return "code_mismatch" if in_link and in_link[0].lower() != code else None


def _is_student_list(rows: list[tuple[int, list[Any]]]) -> bool:
    """The student list check accepts at least one of the rows."""
    try:
        return bool(check_rows(rows).students)
    except StudentListError:
        return False


def _shared_first_column(rows: list[tuple[int, list[Any]]]) -> bool:
    """The grade and section share a column, so the links are in the third column and not in the fourth."""
    links = Counter(
        column for _, row in rows[1:] for column, value in enumerate(row[:4]) if "://" in cell_text(value))
    return links[2] > links[3] or not any(cell_text(value) for _, row in rows for value in row[4:])


def _email_column(rows: list[tuple[int, list[Any]]], width: int) -> int | None:
    """The column with the teachers' emails, after the class name and the teacher's name if they are given."""
    found = Counter(
        column for _, row in rows[1:] for column, value in enumerate(row[width:width + 3], start=width)
        if "@" in cell_text(value))
    return found.most_common(1)[0][0] if found else None


def _email(value: Any) -> str:
    """The address without the invisible direction marks that Arabic sheets can add."""
    text = "".join(character for character in cell_text(value) if unicodedata.category(character) != "Cf")
    return text.removeprefix("mailto:")


def check_class_rows(rows: list[tuple[int, list[Any]]]) -> CheckedClasses:
    """Check every row under one heading row.

    The columns are grade, section, subject, invite link, and class code. The grade and
    section may share the first column. Up to three more columns may follow: the original class
    name as a reminder, which is not stored, the teacher's name, and the teacher's email.
    """
    if _is_student_list(rows):
        raise StudentListError("student_list_file", "This is a student list, not a class links file.")
    combined = _shared_first_column(rows)
    width = 4 if combined else 5
    heading = [cell_text(value) for value in [*rows[0][1], *[None] * width][:width]]
    if not all(heading) or any("://" in value for value in heading):
        raise StudentListError("class_headings", "The first row must be headings for the class columns.")
    if len(rows) == 1:
        raise StudentListError("no_classes", "The file has no classes.")

    classes, problems, first_row = [], [], {}
    email_column = _email_column(rows, width)
    allowed = width + 3 if email_column is None else email_column + 1
    if any(cell_text(value) for value in rows[0][1][allowed:]):
        problems.append(RowProblem(rows[0][0], ["class_columns"]))
    for number, row in rows[1:]:
        cells = [*row, *[None] * (width + 3)]
        found, same_as_row = [], None
        if any(cell_text(value) for value in row[allowed:]):
            found.append("class_columns")
        if combined:
            parsed = parse_class(cells[0])
            grade, section = parsed if isinstance(parsed, tuple) else (None, "")
            if grade is None:
                found.append("class_invalid")
        else:
            grade, section = parse_grade(cells[0]), cell_text(cells[1])
            if grade is None:
                found.append("grade_invalid")
            if not normalize(section) or max(len(section), len(normalize(section))) > MAX_SECTION_LENGTH:
                found.append("section_invalid")
        subject, link, code = (cell_text(value) for value in cells[width - 3:width])
        code = code.lower()
        if not normalize(subject) or max(len(subject), len(normalize(subject))) > MAX_SUBJECT_LENGTH:
            found.append("subject_invalid")
        if not CODE.fullmatch(code):
            found.append("code_invalid")
        if problem := _link_problem(link, code):
            found.append(problem)
        email = _email(cells[email_column]) if email_column is not None else ""
        # The column before the email is the teacher's name, unless it already is the class code.
        teacher = cell_text(cells[email_column - 1]) if email and email_column > width else ""
        if email and (len(email) > MAX_EMAIL_LENGTH or not EMAIL.fullmatch(email)):
            found.append("teacher_email_invalid")
        if len(teacher) > MAX_TEACHER_LENGTH:
            found.append("teacher_invalid")
        if not found:
            item = ListedClass(grade, section, subject, link, code, teacher, email)
            earlier = first_row.setdefault(item.key, number)
            if earlier == number:
                classes.append(item)
            else:
                found.append("class_duplicate")
                same_as_row = earlier
        if found:
            problems.append(RowProblem(number, found, same_as_row))
    return CheckedClasses(classes, problems)


@dataclass
class Classes:
    families: Families

    def __post_init__(self) -> None:
        self.cipher, self.sessions = self.families.cipher, self.families.sessions

    # Import

    def _sections(self, session: Session, term_id: int) -> dict[tuple[str, str], int]:
        """Sections that have students in this term."""
        rows = session.scalars(
            select(Section).where(Section.id.in_(select(Student.section_id).where(Student.term_id == term_id)))
        )
        return {(item.grade, item.name_key): item.id for item in rows}

    def check(self, rows: list[tuple[int, list[Any]]]) -> CheckedClasses:
        """Check the rows, and that each section exists in the current student list."""
        checked = check_class_rows(rows)
        with self.sessions() as session:
            known = self._sections(session, self.families.open_term(session).id)
        if checked.problems:
            return checked
        # Without problems, the classes and the rows under the heading are in the same order.
        unknown = [
            RowProblem(number, ["section_unknown"])
            for (number, _), item in zip(rows[1:], checked.classes, strict=True) if item.section_key not in known
        ]
        return CheckedClasses(checked.classes, unknown)

    def preview(self, classes: list[ListedClass]) -> ClassChanges:
        with self.sessions() as session:
            changes = self._apply(session, classes)
            session.rollback()
        return changes

    def replace(self, classes: list[ListedClass], expected: ClassChanges, actor_id: int | None = None) -> None:
        """Make the current term's classes match the file. Stop if the result is not the expected one.

        A file without any teacher's email leaves the stored teachers as they are.
        """
        with self.sessions.begin() as session:
            changes = self._apply(session, classes)
            if changes != expected:
                raise StudentListError("list_changed", "The stored classes changed. Check the file again.")
            session.add(AuditEvent(actor_user_id=actor_id, action="import_classes", details=asdict(changes)))

    def _apply(self, session: Session, classes: list[ListedClass]) -> ClassChanges:
        term = self.families.open_term(session)
        session.get(Term, term.id, with_for_update=True)
        sections = self._sections(session, term.id)
        stored = {
            (item.section_id, item.subject_key): item
            for item in session.scalars(select(ClassInvite).where(ClassInvite.term_id == term.id))
        }
        with_teachers = any(item.teacher_email for item in classes)
        # A teacher who already uses the app can receive messages for a new class at once.
        accounts = dict(session.execute(
            select(ClassInvite.teacher_email_hash, ClassInvite.teacher_user_id)
            .where(ClassInvite.teacher_user_id.is_not(None))
        ).all())
        added = updated = unchanged = 0
        for position, item in enumerate(classes):
            if item.section_key not in sections:
                raise StudentListError("list_changed", "The student list changed. Check the file again.")
            key = sections[item.section_key], normalize(item.subject)
            invite = stored.pop(key, None)
            if invite is None:
                invite = ClassInvite(term_id=term.id, section_id=key[0], subject_key=key[1])
                session.add(invite)
                added += 1
                new_link = new_teacher = True
            else:
                new_link = self._ways_to_join(invite) != (item.link, item.code)
                new_teacher = with_teachers and self._teacher(invite) != (item.teacher, item.teacher_email)
                updated += new_link or new_teacher
                unchanged += not (new_link or new_teacher)
                if new_link:
                    # A corrected link is offered again to families that skipped the class.
                    session.execute(delete(Enrollment).where(
                        Enrollment.class_invite_id == invite.id, Enrollment.status == "skipped"))
                    if course_key(self._ways_to_join(invite)[0]) != course_key(item.link):
                        # The stored posts belong to another course.
                        session.execute(delete(ClassPost).where(ClassPost.class_invite_id == invite.id))
                        invite.read_at = None
            invite.subject, invite.position = item.subject, position
            if new_link:
                invite.encrypted_link = self.cipher.encrypt(item.link)
                invite.encrypted_code = self.cipher.encrypt(item.code)
            if new_teacher:
                self._set_teacher(invite, item, accounts)
        for item in stored.values():
            session.delete(item)
        session.flush()
        return ClassChanges(added, updated, unchanged, len(stored))

    def _ways_to_join(self, invite: ClassInvite) -> tuple[str, str]:
        return self.cipher.decrypt(invite.encrypted_link).value, self.cipher.decrypt(invite.encrypted_code).value

    def _teacher(self, invite: ClassInvite) -> tuple[str, str]:
        """The teacher's name and email as the file gave them. Either may be empty."""
        name, email = (
            self.cipher.decrypt(value).value if value else ""
            for value in (invite.encrypted_teacher_name, invite.encrypted_teacher_email)
        )
        return name, email

    def _set_teacher(self, invite: ClassInvite, item: ListedClass, accounts: dict[str, int]) -> None:
        """Another email ends the earlier teacher's access at once."""
        email_hash = self.families.names.email_hash(item.teacher_email) if item.teacher_email else None
        if email_hash != invite.teacher_email_hash:
            invite.teacher_email_hash, invite.teacher_user_id = email_hash, accounts.get(email_hash)
        invite.encrypted_teacher_name = self.cipher.encrypt(item.teacher) if item.teacher else None
        invite.encrypted_teacher_email = self.cipher.encrypt(item.teacher_email) if item.teacher_email else None

    def overview(self) -> list[ClassInfo]:
        """Classes of the current term, with progress and without links or codes."""
        joined: dict[int, int] = defaultdict(int)
        skipped: dict[int, set[int]] = defaultdict(set)
        with self.sessions() as session:
            for class_id, status, family_id in session.execute(
                select(Enrollment.class_invite_id, Enrollment.status, FamilyChild.family_id)
                .join(FamilyChild, FamilyChild.student_id == Enrollment.student_id)
            ):
                if status == "joined":
                    joined[class_id] += 1
                else:
                    skipped[class_id].add(family_id)
            rows = session.execute(
                select(ClassInvite, Section).join(Section, Section.id == ClassInvite.section_id)
                .join(Term, Term.id == ClassInvite.term_id).where(Term.is_current)
            ).all()
        rows.sort(key=lambda row: (section_order((row[1].grade, row[1].name_key)), row[0].position))
        due = last_due_read(self.families.clock())
        return [
            ClassInfo(
                item.id, section.grade, section.name, item.subject, joined[item.id], sorted(skipped[item.id]),
                item.read_at is None or item.read_at < due, *self._teacher(item), item.teacher_user_id is not None,
            )
            for item, section in rows
        ]

    # Guided enrollment

    def _child(self, user_id: int, child_id: str) -> Student | None:
        return next((item for item in self.families.children_of(user_id) if str(item.id) == child_id), None)

    def for_child(self, user_id: int, child_id: str) -> list[ChildClass] | None:
        """The classes of a confirmed child's section, or None when the child is not the user's."""
        student = self._child(user_id, child_id)
        if student is None:
            return None
        with self.sessions() as session:
            return [
                ChildClass(invite.id, invite.subject, status, *self._ways_to_join(invite))
                for invite, status in session.execute(
                    select(ClassInvite, Enrollment.status)
                    .outerjoin(Enrollment, (Enrollment.class_invite_id == ClassInvite.id)
                               & (Enrollment.student_id == student.id))
                    .where(ClassInvite.term_id == student.term_id, ClassInvite.section_id == student.section_id)
                    .order_by(ClassInvite.position, ClassInvite.id)
                )
            ]

    def record(self, user_id: int, child_id: str, class_id: int, status: str) -> bool:
        """Keep the family's answer about one class. False when the child or class is not theirs."""
        student = self._child(user_id, child_id)
        if student is None:
            return False
        try:
            with self.sessions.begin() as session:
                invite = session.get(ClassInvite, class_id)
                if invite is None or (invite.term_id, invite.section_id) != (student.term_id, student.section_id):
                    return False
                session.execute(
                    insert(Enrollment).values(student_id=student.id, class_invite_id=class_id, status=status)
                    .on_conflict_do_update(
                        index_elements=[Enrollment.student_id, Enrollment.class_invite_id], set_={"status": status})
                )
        except IntegrityError:  # The child or the class was removed at the same moment.
            return False
        return True


class ProgressRequest(BaseModel):
    status: Literal["joined", "skipped"]


def classes_router(classes: Classes, auth: Auth) -> APIRouter:
    router = APIRouter(include_in_schema=False)
    not_found = HTTPException(status_code=404, detail="Class not found.", headers=NO_STORE)

    @router.get("/children/{child_id}/classes")
    def for_child(
        child_id: str, response: Response, user: SignedInUser = Depends(auth.current_user),
    ) -> list[ChildClass]:
        response.headers.update(NO_STORE)
        found = classes.for_child(user.user_id, child_id)
        if found is None:
            raise not_found
        return found

    @router.post("/children/{child_id}/classes/{class_id}")
    def record(
        child_id: str, class_id: int, body: ProgressRequest, response: Response,
        user: SignedInUser = Depends(auth.current_user),
    ) -> dict[str, bool]:
        response.headers.update(NO_STORE)
        if not classes.record(user.user_id, child_id, class_id, body.status):
            raise not_found
        return {"done": True}

    return router
