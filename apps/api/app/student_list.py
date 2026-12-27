"""Set the current term and import its student list from Excel. Runs on the server machine only."""

import argparse
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from sys import stdout
from typing import Any, TextIO
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from .crypto import SecretKeyError, TokenCipher, load_cipher
from .db import make_engine, make_session_factory
from .models import AuditEvent, FamilyChild, Section, Student, Term
from .names import MINIMUM_NAME_PARTS, NameIndex, is_plausible_name, load_name_index, name_parts, normalize


GRADES = frozenset({"KG1", "KG2", *(str(number) for number in range(1, 13))})
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_NAME_LENGTH = 200
MAX_SECTION_LENGTH = 20


class StudentListError(Exception):
    """The list cannot be used. The message never contains a student's name."""


@dataclass(frozen=True)
class ListedStudent:
    grade: str
    section: str
    name: str = field(repr=False)

    @property
    def section_key(self) -> tuple[str, str]:
        return self.grade, normalize(self.section)


@dataclass(frozen=True)
class CheckedList:
    students: list[ListedStudent]
    problems: list[str]
    shared_names: int


@dataclass(frozen=True)
class Changes:
    added: int
    moved: int
    unchanged: int
    removed: int
    removed_from_families: int


def _text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else " ".join(str(value).split())


def parse_grade(value: Any) -> str | None:
    text = _text(value).upper().replace(" ", "")
    if text.isdecimal():
        text = str(int(text))  # Accepts Arabic-Indic digits and leading zeros.
    return text if text in GRADES else None


def read_rows(path: Path) -> list[tuple[int, list[Any]]]:
    """Return the non-empty rows of the only filled sheet, with their Excel row numbers."""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise StudentListError("The file is larger than 5 MB.")
        workbook = load_workbook(path, read_only=True, data_only=True)
    except (OSError, BadZipFile, InvalidFileException, KeyError, ValueError):
        raise StudentListError("The file could not be opened as an Excel .xlsx workbook.") from None
    filled = []
    try:
        for sheet in workbook.worksheets:
            sheet.reset_dimensions()  # The stored size can be wrong.
            rows = []
            for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                if any(_text(value) for value in row):
                    rows.append((number, list(row)))
                if len(rows) > MAX_ROWS + 1:
                    raise StudentListError(f"The list has more than {MAX_ROWS} students.")
            if rows:
                filled.append(rows)
    finally:
        workbook.close()
    if len(filled) != 1:
        raise StudentListError("The workbook must have exactly one sheet with data.")
    return filled[0]


def check_rows(rows: list[tuple[int, list[Any]]]) -> CheckedList:
    """Check every row: full name, grade, then section, under one heading row."""
    heading = [*rows[0][1], None, None][:3]
    if not all(_text(value) for value in heading) or parse_grade(heading[1]):
        raise StudentListError("The first row must be headings for full name, grade, and section.")
    if len(rows) == 1:
        raise StudentListError("The list has no students.")

    problems: list[str] = []
    students: list[ListedStudent] = []
    first_row: dict[tuple[str, tuple[str, str]], int] = {}
    if any(_text(value) for value in rows[0][1][3:]):
        problems.append(f"Row {rows[0][0]}: only three columns are allowed. Remove the others.")
    for number, row in rows[1:]:
        name, section = _text(row[0]), _text(row[2] if len(row) > 2 else None)
        grade = parse_grade(row[1] if len(row) > 1 else None)
        found = []
        if any(_text(value) for value in row[3:]):
            found.append("only three columns are allowed")
        if not name:
            found.append("the name is empty")
        elif len(name) > MAX_NAME_LENGTH or not is_plausible_name(name):
            found.append("the name has numbers or symbols, or is too long")
        elif len(name_parts(name)) < MINIMUM_NAME_PARTS:
            found.append(f"the name has fewer than {MINIMUM_NAME_PARTS} parts")
        if grade is None:
            found.append("the grade must be KG1, KG2, or a number from 1 to 12")
        if not normalize(section) or len(section) > MAX_SECTION_LENGTH or len(normalize(section)) > MAX_SECTION_LENGTH:
            found.append("the section is empty or too long")
        if not found:
            student = ListedStudent(grade, section, name)
            earlier = first_row.setdefault((normalize(name), student.section_key), number)
            if earlier == number:
                students.append(student)
            else:
                found.append(f"the same name and section are in row {earlier}")
        if found:
            problems.append(f"Row {number}: {'; '.join(found)}.")
    names = Counter(normalize(student.name) for student in students)
    return CheckedList(students, problems, sum(count > 1 for count in names.values()))


@dataclass
class StudentLists:
    cipher: TokenCipher
    names: NameIndex
    sessions: sessionmaker[Session]

    def set_term(self, name: str, starts_on: date, ends_on: date) -> None:
        """Create the term, or update its dates, and make it the current one."""
        name = " ".join(name.split())
        if not name or len(name) > 50:
            raise StudentListError("The term name must have 1 to 50 characters.")
        if ends_on <= starts_on:
            raise StudentListError("The term must end after it starts.")
        with self.sessions.begin() as session:
            session.execute(update(Term).where(Term.is_current).values(is_current=False))
            term = session.scalar(select(Term).where(Term.name == name))
            if term is None:
                term = Term(name=name)
                session.add(term)
            term.starts_on, term.ends_on, term.is_current = starts_on, ends_on, True
            session.flush()
            session.add(AuditEvent(action="set_term", details={
                "term_id": term.id, "starts_on": starts_on.isoformat(), "ends_on": ends_on.isoformat(),
            }))

    def current_term(self) -> str:
        with self.sessions() as session:
            return self._term(session).name

    def _term(self, session: Session, *, lock: bool = False) -> Term:
        query = select(Term).where(Term.is_current)
        term = session.scalar(query.with_for_update() if lock else query)
        if term is None:
            raise StudentListError("Set the current term first with the term command.")
        return term

    def preview(self, students: list[ListedStudent]) -> Changes:
        """Work out the changes without keeping any of them."""
        with self.sessions() as session:
            changes = self._apply(session, students)
            session.rollback()
        return changes

    def replace(self, students: list[ListedStudent], expected: Changes) -> None:
        """Make the current term's list match the file. Stop if the result is not the expected one."""
        with self.sessions.begin() as session:
            changes = self._apply(session, students)
            if changes != expected:
                raise StudentListError("The stored list changed in the meantime. Run the import again.")
            session.add(AuditEvent(action="import_students", details=asdict(changes)))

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


def section_lines(students: list[ListedStudent]) -> list[str]:
    counts = Counter(student.section_key for student in students)
    names = {student.section_key: student.section for student in students}
    order = sorted(counts, key=lambda key: (not key[0].startswith("KG"), len(key[0]), key))
    return [f"  Grade {key[0]}, section {names[key]}: {counts[key]}" for key in order]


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

        checked = check_rows(read_rows(args.file.expanduser()))
        if checked.problems:
            say(f"{len(checked.problems)} rows need correction in Excel. Nothing was saved.")
            for problem in checked.problems:
                say(f"  {problem}")
            return 1
        say(f"{len(checked.students)} students in {len({item.section_key for item in checked.students})} sections.")
        for line in section_lines(checked.students):
            say(line)
        if checked.shared_names:
            say(f"{checked.shared_names} full names are shared by several students. "
                "The administrator links those students.")
        changes = lists.preview(checked.students)
        say(f"Term: {lists.current_term()}. Added {changes.added}, moved {changes.moved}, "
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
