"""Prepare the class links Excel file from the linked Classroom accounts, for the owner to review.

The file holds class names and join codes, so it is private: keep it out of Git and messages.
"""

import argparse
import os
import re
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from sys import stdout
from typing import TextIO

import httpx
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from .classes import CODE
from .crypto import Secret, SecretKeyError
from .google_oauth import OAuthError
from .names import normalize, normalize_section
from .reader_accounts import ReconnectRequired, reader_linking_from_environment
from .student_list import GRADES, parse_grade, section_order
from .sync_measure import ACCOUNT_NUMBERS, BASE_URL, ClassroomApi, ReadFailed, RequestStats


FIELDS = "nextPageToken,courses(id,name,section,enrollmentCode,alternateLink)"
HEADINGS = (
    "Grade", "Section", "Subject", "Invite link", "Class code", "Classroom name (not imported)", "Teacher name",
    "Teacher email",
)
WIDTHS = (8, 10, 28, 60, 14, 50, 28, 34)
UNCLEAR = PatternFill("solid", fgColor="FFF2B3")
REPEATED = PatternFill("solid", fgColor="F8CBAD")

# Normalized Arabic words, as code points because repository files are in English.
# Grades in words, as in "the fifth grade": first to twelfth, and first to tenth without the Arabic article.
ORDINALS = {
    word: str(number)
    for words in (
        ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh",
         "twelfth"),
        (
            "\u0627\u0648\u0644",
            "\u062b\u0627\u0646\u064a",
            "\u062b\u0627\u0644\u062b",
            "\u0631\u0627\u0628\u0639",
            "\u062e\u0627\u0645\u0633",
            "\u0633\u0627\u062f\u0633",
            "\u0633\u0627\u0628\u0639",
            "\u062b\u0627\u0645\u0646",
            "\u062a\u0627\u0633\u0639",
            "\u0639\u0627\u0634\u0631",
        ),
    )
    for number, word in enumerate(words, start=1)
}
ARTICLE, ELEVENTH, TEN = "\u0627\u0644", "\u062d\u0627\u062f\u064a", "\u0639\u0634\u0631"
# The words grade, section, and subject, in the forms used in class names.
LABELS = frozenset({
    "grade", "class", "section",
    "\u0627\u0644\u0635\u0641",
    "\u0635\u0641",
    "\u0644\u0644\u0635\u0641",
    "\u0627\u0644\u0634\u0639\u0628\u0647",
    "\u0634\u0639\u0628\u0647",
    "\u0645\u0627\u062f\u0647",
})


class ClassFileError(Exception):
    """The file was not written. The message contains no class names."""


@dataclass(frozen=True)
class Course:
    name: str = field(repr=False)
    section: str = field(repr=False)
    link: str = field(repr=False)
    code: str = field(repr=False)


@dataclass(frozen=True)
class ClassRow:
    """What the class name says. Anything unclear stays empty for the owner to fill in."""

    grade: str
    section: str
    subject: str

    @property
    def complete(self) -> bool:
        return bool(self.grade and self.section and self.subject)

    @property
    def key(self) -> tuple[str, str, str]:
        return self.grade, normalize_section(self.section), normalize(self.subject)


def _tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(character for character in text if unicodedata.category(character)[0] != "M")
    return re.findall(r"KG\s*[12](?!\d)|\d+|[^\W\d_]+", text, re.IGNORECASE)


def _read_name(text: str) -> tuple[set[str], dict[str, str], list[str]]:
    """Grades, section letters by normalized form, and the remaining words of one text."""
    grades, sections, words = set(), {}, []
    tokens = _tokens(text)
    index = 0
    while index < len(tokens):
        token = tokens[index]
        plain = normalize(token)
        ordinal = plain.removeprefix(ARTICLE)
        following = normalize(tokens[index + 1]) if index + 1 < len(tokens) else ""
        index += 1
        if following == TEN and (ordinal == ELEVENTH or ORDINALS.get(ordinal) == "2"):
            grades.add("11" if ordinal == ELEVENTH else "12")
            index += 1
        elif ordinal in ORDINALS:
            grades.add(ORDINALS[ordinal])
        elif plain.isdecimal() or plain.upper() in GRADES:
            grades.add(parse_grade(token) or "unknown")
        elif len(plain) == 1:
            sections.setdefault(normalize_section(plain), token)
        elif plain not in LABELS:
            words.append(token)
    return grades, sections, words


def guess(course: Course) -> ClassRow:
    """Use a grade or section only when the class name and section field agree on one.

    The subject comes from the class name, or from the section field when the name has none.
    """
    grades, sections, words = _read_name(course.name)
    more_grades, more_sections, more_words = _read_name(course.section)
    grades |= more_grades
    sections = more_sections | sections
    grade = next(iter(grades)) if len(grades) == 1 and grades <= GRADES else ""
    section = next(iter(sections.values())) if len(sections) == 1 else ""
    return ClassRow(grade, section, " ".join(words or more_words))


def read_courses(
    access_token: Callable[[int], Secret], transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Course]:
    """Every active course once, with its code from any account that may see it."""
    courses: dict[str, Course] = {}
    for number in ACCOUNT_NUMBERS:
        try:
            token = access_token(number).value
            with httpx.Client(
                base_url=BASE_URL, headers={"Authorization": f"Bearer {token}"}, transport=transport, timeout=15.0,
            ) as client:
                api = ClassroomApi(client, RequestStats(), sleep)
                for item in api.items("courses", {"courseStates": "ACTIVE", "fields": FIELDS}, "courses"):
                    values = {key: item.get(key) or "" for key in ("id", "name", "section", "alternateLink", "enrollmentCode")}
                    if not values["id"] or not all(isinstance(value, str) for value in values.values()):
                        raise ReadFailed("invalid")
                    earlier = courses.get(values["id"])
                    if earlier is None or not earlier.code:
                        courses[values["id"]] = Course(
                            values["name"], values["section"], values["alternateLink"], values["enrollmentCode"].lower())
        except (ReconnectRequired, OAuthError, ReadFailed):
            raise ClassFileError(f"Account {number} could not be read completely. No file was written.") from None
    return list(courses.values())


def invite_link(course: Course) -> str:
    """Classroom's own invite links are the class link with the code added as cjc."""
    return f"{course.link}?cjc={course.code}" if course.link and CODE.fullmatch(course.code) else course.link


def build_workbook(courses: Sequence[Course]) -> tuple[bytes, int]:
    """The review file, with rows that need attention first, and the number of those rows."""
    rows = [(guess(course), course) for course in courses]
    found = Counter(row.key for row, _ in rows if row.complete)

    def ready(row: tuple[ClassRow, Course]) -> bool:
        # The import refuses two classes for the same section and subject, so the owner chooses one.
        return found[row[0].key] == 1 and bool(CODE.fullmatch(row[1].code)) and bool(row[1].link)

    rows.sort(key=lambda row: (ready(row), section_order(row[0].key[:2]), row[0].key[2], row[1].name))
    book = Workbook()
    sheet = book.active
    sheet.append(HEADINGS)
    for cell, width in zip(sheet[1], WIDTHS, strict=True):
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.freeze_panes = "A2"
    for number, (row, course) in enumerate(rows, start=2):
        original = " | ".join(text for text in (course.name, course.section) if text)
        values = (row.grade, row.section, row.subject, invite_link(course), course.code, original)
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(number, column)
            if value:
                cell.value = value
                cell.data_type = "s"  # A class name that starts with = stays text, not a formula.
            else:
                cell.fill = UNCLEAR
            if column <= 3 and found[row.key] > 1:
                cell.fill = REPEATED
    output = BytesIO()
    book.save(output)
    return output.getvalue(), sum(not ready(row) for row in rows)


def write_private(path: Path, content: bytes) -> None:
    """Create the file for its owner only, and never replace an existing one."""
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(content)
    except FileExistsError:
        raise ClassFileError("The output file already exists. Choose another name.") from None
    except OSError:
        raise ClassFileError("The output file could not be written.") from None


def main(
    argv: Sequence[str] | None = None, output: TextIO = stdout,
    access_token: Callable[[int], Secret] | None = None, transport: httpx.BaseTransport | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="New .xlsx file, outside the repository.")
    path = parser.parse_args(argv).file.expanduser()
    try:
        if path.suffix.lower() != ".xlsx":
            raise ClassFileError("The output file name must end in .xlsx.")
        if path.exists():
            raise ClassFileError("The output file already exists. Choose another name.")
        if access_token is None:
            linking = reader_linking_from_environment()
            if linking is None:
                raise ClassFileError("Set ADMIN_SETUP_KEY to use the linked accounts.")
            access_token = linking.access_token
        courses = read_courses(access_token, transport)
        content, unclear = build_workbook(courses)
        write_private(path, content)
    except (ClassFileError, OAuthError, SecretKeyError) as error:
        print(str(error), file=output)
        return 1
    print(f"Wrote {len(courses)} classes. {unclear} rows at the top need attention.", file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
