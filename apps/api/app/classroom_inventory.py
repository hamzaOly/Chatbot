"""Export a local, read-only Classroom course inventory for mapping review."""

import argparse
import csv
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from getpass import GetPassWarning
from pathlib import Path

import httpx

from .classroom import optional_string
from .classroom_probe import hidden_input


CSV_COLUMNS = (
    "course_id", "course_name", "source_section", "course_state", "accessible_accounts",
    "metadata_conflict", "grade", "section", "subject", "review_status",
)


class InventoryError(Exception):
    """A complete course list could not be obtained."""


@dataclass(frozen=True)
class Course:
    course_id: str
    name: str
    section: str
    state: str


@dataclass
class InventoryEntry:
    course: Course
    accounts: set[int] = field(default_factory=set)
    metadata_conflict: bool = False


def read_courses(
    access_token: str, *, active_only: bool = False, transport: httpx.BaseTransport | None = None
) -> list[Course]:
    if not access_token or any(char.isspace() for char in access_token):
        raise InventoryError("Expected a Google OAuth access token.")

    params = {"fields": "nextPageToken,courses(id,name,section,courseState)", "pageSize": "100"}
    if active_only:
        params["courseStates"] = "ACTIVE"
    courses: list[Course] = []
    seen_tokens: set[str] = set()

    with httpx.Client(
        base_url="https://classroom.googleapis.com/v1/",
        headers={"Authorization": f"Bearer {access_token}"},
        transport=transport,
        timeout=15.0,
    ) as client:
        while True:
            try:
                response = client.get("courses", params=params)
                response.raise_for_status()
                payload = response.json()
            except httpx.HTTPStatusError as error:
                raise InventoryError(
                    f"Google Classroom returned HTTP {error.response.status_code}."
                ) from None
            except (httpx.RequestError, ValueError):
                raise InventoryError("Could not read the Classroom course list.") from None

            if not isinstance(payload, dict) or not isinstance(payload.get("courses", []), list):
                raise InventoryError("Google Classroom returned an invalid course list.")

            for item in payload.get("courses", []):
                course_id = optional_string(item, "id") if isinstance(item, dict) else None
                if not course_id:
                    raise InventoryError("Google Classroom returned a course without an ID.")
                courses.append(Course(
                    course_id,
                    optional_string(item, "name") or "",
                    optional_string(item, "section") or "",
                    optional_string(item, "courseState") or "",
                ))

            token = payload.get("nextPageToken")
            if token is None or token == "":
                return courses
            if not isinstance(token, str) or token in seen_tokens:
                raise InventoryError("Could not complete Classroom course pagination.")
            seen_tokens.add(token)
            params["pageToken"] = token


def merge_courses(account_courses: Iterable[tuple[int, list[Course]]]) -> list[InventoryEntry]:
    entries: dict[str, InventoryEntry] = {}
    for account, courses in account_courses:
        for course in courses:
            entry = entries.setdefault(course.course_id, InventoryEntry(course))
            entry.accounts.add(account)
            if entry.course != course:
                entry.metadata_conflict = True
    return sorted(entries.values(), key=lambda entry: (entry.course.name.casefold(), entry.course.course_id))


def spreadsheet_text(value: str) -> str:
    if value.startswith(("\t", "\n", "\r")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_inventory(path: Path, entries: list[InventoryEntry]) -> None:
    with open(
        path, "x", newline="", encoding="utf-8-sig",
        opener=lambda filename, flags: os.open(filename, flags, 0o600),
    ) as output:
        writer = csv.writer(output)
        writer.writerow(CSV_COLUMNS)
        for entry in entries:
            course = entry.course
            writer.writerow((
                spreadsheet_text(course.course_id),
                spreadsheet_text(course.name),
                spreadsheet_text(course.section),
                spreadsheet_text(course.state),
                "|".join(str(account) for account in sorted(entry.accounts)),
                "yes" if entry.metadata_conflict else "no",
                "", "", "", "pending",
            ))


def collect_inventory(
    account_count: int,
    output: Path,
    *,
    read_token: Callable[[str], str],
    fetch_courses: Callable[[str], list[Course]],
    report: Callable[[str], None] = print,
) -> int:
    if output.exists():
        report("The output file already exists. Select another path.")
        return 1

    account_courses = []
    for number in range(1, account_count + 1):
        try:
            token = read_token(f"Account {number}/{account_count} access token: ")
            try:
                courses = fetch_courses(token)
            finally:
                del token
        except (GetPassWarning, EOFError, KeyboardInterrupt):
            report("Inventory stopped. No CSV was created.")
            return 1
        except InventoryError as error:
            report(f"Account {number}: {error} No CSV was created.")
            return 1
        account_courses.append((number, courses))
        report(f"Account {number}: {len({course.course_id for course in courses})} unique courses.")

    entries = merge_courses(account_courses)
    try:
        write_inventory(output, entries)
    except OSError as error:
        report(f"Could not write the CSV ({error.strerror}).")
        return 1
    shared = sum(len(entry.accounts) > 1 for entry in entries)
    report(f"Unique courses: {len(entries)}. Shared across accounts: {shared}.")
    report(f"CSV saved: {output}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accounts", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--active-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path.home() / "al-safwa-classroom-inventory.csv")
    args = parser.parse_args()
    return collect_inventory(
        args.accounts,
        args.output.expanduser(),
        read_token=hidden_input,
        fetch_courses=lambda token: read_courses(token, active_only=args.active_only),
    )


if __name__ == "__main__":
    raise SystemExit(main())
