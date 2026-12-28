"""Set the current term and its holidays, and import its student list from Excel."""

import argparse
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from io import BytesIO
from pathlib import Path
from sys import stdout
from typing import Any, TextIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from .crypto import SecretKeyError, TokenCipher, load_cipher
from .db import make_engine, make_session_factory
from .models import AuditEvent, FamilyChild, Holiday, Section, Student, Term
from .names import (
    MINIMUM_NAME_PARTS, NameIndex, is_plausible_name, load_name_index, name_parts, normalize, normalize_section,
)


GRADES = frozenset({"KG1", "KG2", *(str(number) for number in range(1, 13))})
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_UNPACKED_BYTES = 60 * 1024 * 1024
MAX_ROWS = 5000
MAX_NAME_LENGTH = 200
MAX_PERIOD_NAME = 50  # The name of a term or a holiday.
MAX_SECTION_LENGTH = 20
CLASSROOM_URL = "https://classroom.google.com/"


class StudentListError(Exception):
    """The list cannot be used. The message never contains a student's name.

    The code lets the dashboard show its own text.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


PROBLEM_TEXT = {
    "extra_columns": "only three columns are allowed",
    "name_empty": "the name is empty",
    "name_invalid": "the name has numbers or symbols, or is too long",
    "name_short": f"the name has fewer than {MINIMUM_NAME_PARTS} parts",
    "grade_invalid": "the grade must be KG1, KG2, or a number from 1 to 12",
    "section_invalid": "the section is empty or too long",
    "class_invalid": "the class must be a grade and a section, for example KG2 B or 5 B",
    "two_sections": "the student has more than one section",
    "duplicate": "the same name and section are in an earlier row",
}


@dataclass(frozen=True)
class RowProblem:
    """What is wrong in one Excel row, without its content."""

    row: int
    codes: list[str]
    same_as_row: int | None = None

    def __str__(self) -> str:
        texts = [PROBLEM_TEXT.get(code, code) for code in self.codes]
        if self.same_as_row is not None:
            texts[-1] += f", row {self.same_as_row}"
        return f"Row {self.row}: {'; '.join(texts)}."


@dataclass(frozen=True)
class ListedStudent:
    grade: str
    section: str
    name: str = field(repr=False)

    @property
    def section_key(self) -> tuple[str, str]:
        return self.grade, normalize_section(self.section)


@dataclass(frozen=True)
class CheckedList:
    students: list[ListedStudent]
    problems: list[RowProblem]
    shared_names: int


@dataclass(frozen=True)
class SectionCount:
    grade: str
    section: str
    students: int


@dataclass(frozen=True)
class HolidayInfo:
    holiday_id: int
    name: str
    starts_on: date
    ends_on: date


@dataclass(frozen=True)
class TermInfo:
    name: str
    starts_on: date
    ends_on: date
    sections: list[SectionCount]
    holidays: list[HolidayInfo]


@dataclass(frozen=True)
class Changes:
    added: int
    moved: int
    unchanged: int
    removed: int
    removed_from_families: int


def cell_text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else " ".join(str(value).split())


def parse_grade(value: Any) -> str | None:
    text = cell_text(value).upper().replace(" ", "")
    if text.isdecimal():
        text = str(int(text))  # Accepts Arabic-Indic digits and leading zeros.
    return text if text in GRADES else None


def parse_class(value: Any) -> tuple[str, str] | str:
    """Split a cell such as "KG2 B" into grade and section, or return the problem code."""
    text = cell_text(value)
    if "/" in text:
        parts = [parse_class(part) for part in text.split("/")]
        return "two_sections" if all(isinstance(part, tuple) for part in parts) else "class_invalid"
    words = text.split()
    for grade_words, section_words in ((words[:1], words[1:]), (words[:2], words[2:]), (words[-1:], words[:-1])):
        grade, section = parse_grade("".join(grade_words)), " ".join(section_words)
        if grade and normalize(section) and max(len(section), len(normalize(section))) <= MAX_SECTION_LENGTH:
            return grade, section
    return "class_invalid"


def read_file(path: Path) -> bytes:
    try:
        with path.open("rb") as file:
            return file.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise StudentListError("file_unreadable", "The file could not be opened.") from None


def read_rows(content: bytes) -> list[tuple[int, list[Any]]]:
    """Return the non-empty rows of the only filled sheet, with their Excel row numbers."""
    if len(content) > MAX_FILE_BYTES:
        raise StudentListError("file_too_large", "The file is larger than 5 MB.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise StudentListError("file_too_large", "The file is too large when unpacked.")
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except (OSError, BadZipFile, InvalidFileException, KeyError, ValueError):
        raise StudentListError(
            "file_unreadable", "The file could not be opened as an Excel .xlsx workbook."
        ) from None
    filled = []
    try:
        for sheet in workbook.worksheets:
            sheet.reset_dimensions()  # The stored size can be wrong.
            rows = []
            for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if any(cell_text(value) for value in row):
                    rows.append((number, list(row)))
                if len(rows) > MAX_ROWS + 1:
                    raise StudentListError("too_many_rows", f"The list has more than {MAX_ROWS} students.")
            if rows:
                filled.append(rows)
    finally:
        workbook.close()
    if len(filled) != 1:
        raise StudentListError("one_sheet", "The workbook must have exactly one sheet with data.")
    return filled[0]


def check_rows(rows: list[tuple[int, list[Any]]]) -> CheckedList:
    """Check every row under one heading row.

    The columns are full name, grade, and section, or full name and one class column that
    holds the grade and the section together.
    """
    if any(cell_text(value).startswith(CLASSROOM_URL) for _, row in rows for value in row):
        raise StudentListError("class_links_file", "This is a class links file, not a student list.")
    two_columns = not any(cell_text(value) for _, row in rows for value in row[2:])
    heading = [*rows[0][1], None, None][:2 if two_columns else 3]
    is_data = isinstance(parse_class(heading[1]), tuple) or parse_grade(heading[1])
    if not all(cell_text(value) for value in heading) or is_data:
        raise StudentListError(
            "headings_missing", "The first row must be headings for full name, grade, and section."
        )
    if len(rows) == 1:
        raise StudentListError("no_students", "The list has no students.")

    problems: list[RowProblem] = []
    students: list[ListedStudent] = []
    first_row: dict[tuple[str, tuple[str, str]], int] = {}
    if any(cell_text(value) for value in rows[0][1][3:]):
        problems.append(RowProblem(rows[0][0], ["extra_columns"]))
    for number, row in rows[1:]:
        name, second = cell_text(row[0]), row[1] if len(row) > 1 else None
        class_problem = None
        if two_columns:
            parsed = parse_class(second)
            grade, section = parsed if isinstance(parsed, tuple) else (None, "")
            class_problem = parsed if isinstance(parsed, str) else None
        else:
            grade, section = parse_grade(second), cell_text(row[2] if len(row) > 2 else None)
        found, same_as_row = [], None
        if any(cell_text(value) for value in row[3:]):
            found.append("extra_columns")
        if not name:
            found.append("name_empty")
        elif len(name) > MAX_NAME_LENGTH or not is_plausible_name(name):
            found.append("name_invalid")
        elif len(name_parts(name)) < MINIMUM_NAME_PARTS:
            found.append("name_short")
        if class_problem:
            found.append(class_problem)
        elif grade is None:
            found.append("grade_invalid")
        if not class_problem and (
            not normalize(section) or max(len(section), len(normalize(section))) > MAX_SECTION_LENGTH
        ):
            found.append("section_invalid")
        if not found:
            student = ListedStudent(grade, section, name)
            earlier = first_row.setdefault((normalize(name), student.section_key), number)
            if earlier == number:
                students.append(student)
            else:
                found.append("duplicate")
                same_as_row = earlier
        if found:
            problems.append(RowProblem(number, found, same_as_row))
    names = Counter(normalize(student.name) for student in students)
    return CheckedList(students, problems, sum(count > 1 for count in names.values()))


def section_order(key: tuple[str, str]) -> tuple:
    return not key[0].startswith("KG"), len(key[0]), key


def count_sections(students: list[ListedStudent]) -> list[SectionCount]:
    counts = Counter(student.section_key for student in students)
    names = {student.section_key: student.section for student in students}
    return [SectionCount(key[0], names[key], counts[key]) for key in sorted(counts, key=section_order)]


@dataclass
class StudentLists:
    cipher: TokenCipher
    names: NameIndex
    sessions: sessionmaker[Session]

    def set_term(self, name: str, starts_on: date, ends_on: date, actor_id: int | None = None) -> None:
        """Create the term, or update its dates, and make it the current one."""
        name = " ".join(name.split())
        if not name or len(name) > MAX_PERIOD_NAME:
            raise StudentListError("term_name", f"The term name must have 1 to {MAX_PERIOD_NAME} characters.")
        if ends_on <= starts_on:
            raise StudentListError("term_dates", "The term must end after it starts.")
        with self.sessions.begin() as session:
            session.execute(update(Term).where(Term.is_current).values(is_current=False))
            term = session.scalar(select(Term).where(Term.name == name))
            if term is None:
                term = Term(name=name)
                session.add(term)
            term.starts_on, term.ends_on, term.is_current = starts_on, ends_on, True
            session.flush()
            session.add(AuditEvent(actor_user_id=actor_id, action="set_term", details={
                "term_id": term.id, "starts_on": starts_on.isoformat(), "ends_on": ends_on.isoformat(),
            }))

    def current_term(self) -> TermInfo | None:
        with self.sessions() as session:
            term = session.scalar(select(Term).where(Term.is_current))
            if term is None:
                return None
            rows = session.execute(
                select(Section, func.count()).join(Student, Student.section_id == Section.id)
                .where(Student.term_id == term.id).group_by(Section.id)
            ).all()
            rows.sort(key=lambda row: section_order((row[0].grade, row[0].name_key)))
            holidays = session.scalars(
                select(Holiday).where(Holiday.term_id == term.id).order_by(Holiday.starts_on, Holiday.id))
            return TermInfo(
                term.name, term.starts_on, term.ends_on,
                [SectionCount(section.grade, section.name, count) for section, count in rows],
                [HolidayInfo(item.id, item.name, item.starts_on, item.ends_on) for item in holidays],
            )

    def add_holiday(self, name: str, starts_on: date, ends_on: date, actor_id: int | None = None) -> None:
        """Add days off to the current term. The next answers already follow them."""
        name = " ".join(name.split())
        if not name or len(name) > MAX_PERIOD_NAME:
            raise StudentListError("holiday_name", f"The holiday name must have 1 to {MAX_PERIOD_NAME} characters.")
        if ends_on < starts_on:
            raise StudentListError("holiday_dates", "The holiday must not end before it starts.")
        with self.sessions.begin() as session:
            term = self._term(session)
            # Most often a wrong year, which would otherwise go unnoticed.
            if starts_on < term.starts_on or ends_on > term.ends_on:
                raise StudentListError("holiday_outside_term", "The holiday must be within the term's dates.")
            holiday = Holiday(term_id=term.id, name=name, starts_on=starts_on, ends_on=ends_on)
            session.add(holiday)
            session.flush()
            self._audit_holiday(session, actor_id, "add_holiday", holiday)

    def remove_holiday(self, holiday_id: int, actor_id: int | None = None) -> None:
        with self.sessions.begin() as session:
            holiday = session.get(Holiday, holiday_id)
            if holiday is None:
                raise StudentListError("no_holiday", "This holiday is no longer saved.")
            session.delete(holiday)
            self._audit_holiday(session, actor_id, "remove_holiday", holiday)

    @staticmethod
    def _audit_holiday(session: Session, actor_id: int | None, action: str, holiday: Holiday) -> None:
        session.add(AuditEvent(actor_user_id=actor_id, action=action, details={
            "holiday_id": holiday.id,
            "starts_on": holiday.starts_on.isoformat(), "ends_on": holiday.ends_on.isoformat(),
        }))

    def _term(self, session: Session, *, lock: bool = False) -> Term:
        query = select(Term).where(Term.is_current)
        term = session.scalar(query.with_for_update() if lock else query)
        if term is None:
            raise StudentListError("no_term", "Set the current term first with the term command.")
        return term

    def preview(self, students: list[ListedStudent]) -> Changes:
        """Work out the changes without keeping any of them."""
        with self.sessions() as session:
            changes = self._apply(session, students)
            session.rollback()
        return changes

    def replace(
        self, students: list[ListedStudent], expected: Changes, actor_id: int | None = None,
    ) -> None:
        """Make the current term's list match the file. Stop if the result is not the expected one."""
        with self.sessions.begin() as session:
            changes = self._apply(session, students)
            if changes != expected:
                raise StudentListError("list_changed", "The stored list changed in the meantime. Run the import again.")
            session.add(AuditEvent(
                actor_user_id=actor_id, action="import_students", details=asdict(changes),
            ))

    def _apply(self, session: Session, students: list[ListedStudent]) -> Changes:
        term = self._term(session, lock=True)
        sections = {(item.grade, item.name_key): item for item in session.scalars(select(Section))}
        for student in students:
            if student.section_key not in sections:
                grade, key = student.section_key
                sections[student.section_key] = Section(grade=grade, name=student.section, name_key=key)
                session.add(sections[student.section_key])
        session.flush()

        stored: dict[str, dict[int, Student]] = defaultdict(dict)
        for item in session.scalars(select(Student).where(Student.term_id == term.id)):
            stored[item.name_hash][item.section_id] = item
        listed: dict[str, dict[int, ListedStudent]] = defaultdict(dict)
        for student in students:
            listed[self.names.hash(student.name)][sections[student.section_key].id] = student

        added = moved = unchanged = 0
        removed: list[Student] = []
        for name_hash in stored.keys() | listed.keys():
            old, new = dict(stored.get(name_hash, {})), dict(listed.get(name_hash, {}))
            # One student with this name before and after: the same child, perhaps in a new section.
            # With a shared name nobody can tell who moved, so a changed section is a new student.
            if len(old) == len(new) == 1:
                (item,), ((section_id, student),) = old.values(), new.items()
                if item.section_id == section_id:
                    unchanged += 1
                else:
                    item.section_id = section_id
                    moved += 1
                item.encrypted_name = self.cipher.encrypt(student.name)
                continue
            for section_id, student in new.items():
                if section_id in old:
                    old.pop(section_id).encrypted_name = self.cipher.encrypt(student.name)
                    unchanged += 1
                else:
                    session.add(Student(
                        term_id=term.id, section_id=section_id, name_hash=name_hash,
                        encrypted_name=self.cipher.encrypt(student.name),
                    ))
                    added += 1
            removed.extend(old.values())
        in_families = session.scalar(
            select(func.count()).select_from(FamilyChild)
            .where(FamilyChild.student_id.in_([item.id for item in removed]))
        )
        for item in removed:
            session.delete(item)
        session.flush()
        return Changes(added, moved, unchanged, len(removed), in_families)


def local_student_lists() -> StudentLists:
    return StudentLists(load_cipher(), load_name_index(), make_session_factory(make_engine()))


def main(
    argv: Sequence[str] | None = None, output: TextIO = stdout, lists: StudentLists | None = None,
    ask: Callable[[str], str] = input,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    term = commands.add_parser("term", help="Create or update a term and make it current.")
    term.add_argument("name")
    term.add_argument("starts_on", type=date.fromisoformat, help="First day, for example 2027-01-31.")
    term.add_argument("ends_on", type=date.fromisoformat, help="Last day.")
    for name, text in (("check", "Check a file and save nothing."),
                       ("import", "Check a file, show the changes, and save them after confirmation.")):
        commands.add_parser(name, help=text).add_argument("file", type=Path)
    args = parser.parse_args(argv)

    def say(text: str) -> None:
        print(text, file=output)

    try:
        lists = lists or local_student_lists()
        if args.command == "term":
            lists.set_term(args.name, args.starts_on, args.ends_on)
            say(f"The current term runs from {args.starts_on} to {args.ends_on}.")
            return 0

        checked = check_rows(read_rows(read_file(args.file.expanduser())))
        if checked.problems:
            say(f"{len(checked.problems)} rows need correction in Excel. Nothing was saved.")
            for problem in checked.problems:
                say(f"  {problem}")
            return 1
        sections = count_sections(checked.students)
        say(f"{len(checked.students)} students in {len(sections)} sections.")
        for item in sections:
            say(f"  Grade {item.grade}, section {item.section}: {item.students}")
        if checked.shared_names:
            say(f"{checked.shared_names} full names are shared by several students. "
                "The administrator links those students.")
        changes = lists.preview(checked.students)
        say(f"Term: {lists.current_term().name}. Added {changes.added}, moved {changes.moved}, "
            f"unchanged {changes.unchanged}, removed {changes.removed}.")
        if changes.removed_from_families:
            say(f"{changes.removed_from_families} removed students are linked to families, which lose access to them.")
        if args.command == "check":
            say("Nothing was saved.")
            return 0
        if ask("Type yes to save these changes: ").strip().lower() != "yes":
            say("Nothing was saved.")
            return 1
        lists.replace(checked.students, changes)
        say("The student list was saved.")
        return 0
    except (StudentListError, SecretKeyError) as error:
        say(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
