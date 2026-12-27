"""Class invite links and codes: the Excel import, and guided enrollment for a family's children."""

import re
from collections import defaultdict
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
from .names import normalize
from .posts import last_due_read
from .student_list import (
    MAX_SECTION_LENGTH, RowProblem, StudentListError, cell_text, check_rows, parse_class, parse_grade, section_order,
)


MAX_SUBJECT_LENGTH = 50
MAX_LINK_LENGTH = 300
CODE = re.compile(r"[a-z0-9]{5,12}")


@dataclass(frozen=True)
class ListedClass:
    grade: str
    section: str
    subject: str
    link: str = field(repr=False)
    code: str = field(repr=False)

    @property
    def section_key(self) -> tuple[str, str]:
        return self.grade, normalize(self.section)

    @property
    def key(self) -> tuple[str, str, str]:
        return *self.section_key, normalize(self.subject)


@dataclass(frozen=True)
class CheckedClasses:
    classes: list[ListedClass]
    problems: list[RowProblem]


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


def check_class_rows(rows: list[tuple[int, list[Any]]]) -> CheckedClasses:
    """Check every row under one heading row.

    The columns are grade, section, subject, invite link, and class code. The grade and
    section may share the first column. With five columns, a sixth may hold the original class
    name as a reminder. It is not read further or stored.
    """
    if _is_student_list(rows):
        raise StudentListError("student_list_file", "This is a student list, not a class links file.")
    combined = not any(cell_text(value) for _, row in rows for value in row[4:])
    width = 4 if combined else 5
    heading = [cell_text(value) for value in [*rows[0][1], *[None] * width][:width]]
    if not all(heading) or any("://" in value for value in heading):
        raise StudentListError("class_headings", "The first row must be headings for the class columns.")
    if len(rows) == 1:
        raise StudentListError("no_classes", "The file has no classes.")

    classes, problems, first_row = [], [], {}
    allowed = width if combined else width + 1
    if any(cell_text(value) for value in rows[0][1][allowed:]):
        problems.append(RowProblem(rows[0][0], ["class_columns"]))
    for number, row in rows[1:]:
        cells = [*row, *[None] * width]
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
        if not found:
            item = ListedClass(grade, section, subject, link, code)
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
        """Make the current term's classes match the file. Stop if the result is not the expected one."""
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
            elif self._ways_to_join(invite) == (item.link, item.code):
                invite.subject, invite.position = item.subject, position
                unchanged += 1
                continue
            else:
                updated += 1
                # A corrected link is offered again to families that skipped the class.
                session.execute(delete(Enrollment).where(
                    Enrollment.class_invite_id == invite.id, Enrollment.status == "skipped"))
                if course_key(self._ways_to_join(invite)[0]) != course_key(item.link):
                    # The stored posts belong to another course.
                    session.execute(delete(ClassPost).where(ClassPost.class_invite_id == invite.id))
                    invite.read_at = None
            invite.subject, invite.position = item.subject, position
            invite.encrypted_link = self.cipher.encrypt(item.link)
            invite.encrypted_code = self.cipher.encrypt(item.code)
        for item in stored.values():
            session.delete(item)
        session.flush()
        return ClassChanges(added, updated, unchanged, len(stored))

    def _ways_to_join(self, invite: ClassInvite) -> tuple[str, str]:
        return self.cipher.decrypt(invite.encrypted_link).value, self.cipher.decrypt(invite.encrypted_code).value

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
                item.read_at is None or item.read_at < due,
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
