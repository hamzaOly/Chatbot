"""Measure one read-only pass over the reader accounts' Classroom courses, keeping counts only.

Every request names the fields it needs, so Google returns no post text, titles, links,
or course names. The figures are stored in one sync_run row and printed as counts.
"""

import argparse
import re
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from sys import stdout
from typing import Any, TextIO

import httpx
from sqlalchemy import func, update
from sqlalchemy.orm import Session, sessionmaker

from .crypto import Secret
from .google_oauth import OAuthError
from .models import SyncRun
from .reader_accounts import ReconnectRequired, reader_linking_from_environment


BASE_URL = "https://classroom.googleapis.com/v1/"
ACCOUNT_NUMBERS = (1, 2, 3, 4)
RETRY_DELAYS = (1, 2, 4, 8)
MAX_RETRY_AFTER = 60
FALLBACK_REASONS = frozenset({"403", "404"})
COURSE_FIELDS = "nextPageToken,courses(id,courseState)"
TAUGHT_FIELDS = "nextPageToken,courses(id)"
POST_FIELDS = "id,courseId,state,creationTime,scheduledTime,updateTime"
GOOGLE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass(frozen=True)
class PostType:
    kind: str
    path: str
    result_key: str
    state_parameter: str


POST_TYPES = (
    PostType("announcement", "announcements", "announcements", "announcementStates"),
    PostType("coursework", "courseWork", "courseWork", "courseWorkStates"),
    PostType("material", "courseWorkMaterials", "courseWorkMaterial", "courseWorkMaterialStates"),
)


class ReadFailed(Exception):
    """A Classroom list could not be read completely."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Classroom read failed: {reason}.")
        self.reason = reason


@dataclass
class RequestStats:
    total: int = 0
    retries: int = 0
    by_status: Counter[str] = field(default_factory=Counter)

    def counts(self) -> dict[str, Any]:
        return {"total": self.total, "retries": self.retries, "by_status": dict(sorted(self.by_status.items()))}


def _retry_delay(response: httpx.Response | None, default: int) -> int:
    value = response.headers.get("Retry-After", "") if response is not None else ""
    return min(int(value), MAX_RETRY_AFTER) if value.isdigit() else default


class ClassroomApi:
    """GET requests for one account. Retries 429, 5xx, and network errors."""

    def __init__(self, client: httpx.Client, stats: RequestStats, sleep: Callable[[float], None]) -> None:
        self.client = client
        self.stats = stats
        self.sleep = sleep

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        attempt = 0
        while True:
            self.stats.total += 1
            response = None
            try:
                response = self.client.get(path, params=params)
                status = str(response.status_code)
            except httpx.RequestError:
                status = "network"
            self.stats.by_status[status] += 1
            if response is not None and response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    raise ReadFailed("invalid") from None
                if not isinstance(payload, dict):
                    raise ReadFailed("invalid")
                return payload
            retryable = response is None or response.status_code == 429 or response.status_code >= 500
            if not retryable or attempt >= len(RETRY_DELAYS):
                raise ReadFailed(status)
            self.stats.retries += 1
            self.sleep(_retry_delay(response, RETRY_DELAYS[attempt]))
            attempt += 1

    def items(self, path: str, params: dict[str, Any], result_key: str) -> Iterator[dict[str, Any]]:
        params = dict(params)
        seen_tokens: set[str] = set()
        while True:
            payload = self.get(path, params)
            items = payload.get(result_key, [])
            if not isinstance(items, list):
                raise ReadFailed("invalid")
            for item in items:
                if not isinstance(item, dict):
                    raise ReadFailed("invalid")
                yield item
            token = payload.get("nextPageToken")
            if token is None or token == "":
                return
            if not isinstance(token, str) or token in seen_tokens:
                raise ReadFailed("pagination")
            seen_tokens.add(token)
            params["pageToken"] = token


def text_of(item: dict[str, Any], key: str) -> str | None:
    value = item.get(key)
    return value if isinstance(value, str) and value.strip() else None


def id_of(item: dict[str, Any]) -> str:
    value = text_of(item, "id")
    if value is None or not GOOGLE_ID.fullmatch(value):
        raise ReadFailed("invalid")
    return value


@dataclass
class AccountCourses:
    states: dict[str, str]
    links: dict[str, str]
    taught_active: set[str]


def list_courses(api: ClassroomApi, fields: str = COURSE_FIELDS) -> AccountCourses:
    states, links = {}, {}
    for item in api.items("courses", {"fields": fields}, "courses"):
        course_id = id_of(item)
        states[course_id] = text_of(item, "courseState") or "UNSPECIFIED"
        links[course_id] = text_of(item, "alternateLink") or ""
    taught = {
        id_of(item)
        for item in api.items(
            "courses", {"teacherId": "me", "courseStates": "ACTIVE", "fields": TAUGHT_FIELDS}, "courses"
        )
    }
    return AccountCourses(states, links, taught)


@dataclass
class OpenAccounts:
    """The accounts that answered, with the courses each of them sees."""

    report: dict[str, dict[str, Any]] = field(default_factory=dict)
    listings: dict[int, AccountCourses] = field(default_factory=dict)
    apis: dict[int, ClassroomApi] = field(default_factory=dict)

    def readers(self) -> dict[str, list[int]]:
        """The accounts that see each active course. An account that teaches it comes first."""
        readers: dict[str, list[int]] = {}
        for number, listing in self.listings.items():
            for course_id, state in listing.states.items():
                if state == "ACTIVE":
                    readers.setdefault(course_id, []).append(number)
        for course_id, numbers in readers.items():
            numbers.sort(key=lambda n: course_id not in self.listings[n].taught_active)
        return readers

    def read[Result](self, numbers: Sequence[int], work: Callable[[int], Result]) -> Result:
        """Read one course. The next account is tried only when this one may not see it."""
        for number in numbers[:-1]:
            try:
                return work(number)
            except ReadFailed as error:
                if error.reason not in FALLBACK_REASONS:
                    raise
        return work(numbers[-1])


@contextmanager
def open_accounts(
    numbers: Sequence[int], access_token: Callable[[int], Secret], stats: RequestStats, *,
    transport: httpx.BaseTransport | None, sleep: Callable[[float], None], clock: Callable[[], float],
    fields: str = COURSE_FIELDS,
) -> Iterator[OpenAccounts]:
    """List the courses of every account. One that fails is reported, and the others continue."""
    accounts = OpenAccounts()
    with ExitStack() as stack:
        for number in numbers:
            started = clock()
            try:
                token = access_token(number).value
            except ReconnectRequired:
                accounts.report[str(number)] = {"status": "reconnect_required"}
                continue
            except OAuthError:
                accounts.report[str(number)] = {"status": "token_failed"}
                continue
            client = stack.enter_context(httpx.Client(
                base_url=BASE_URL, headers={"Authorization": f"Bearer {token}"},
                transport=transport, timeout=15.0,
            ))
            del token
            api = ClassroomApi(client, stats, sleep)
            try:
                listing = list_courses(api, fields)
            except ReadFailed as error:
                accounts.report[str(number)] = {"status": "failed", "reason": error.reason}
                continue
            accounts.listings[number] = listing
            accounts.apis[number] = api
            accounts.report[str(number)] = {
                "status": "read",
                "courses_by_state": dict(sorted(Counter(listing.states.values()).items())),
                "taught_active": len(listing.taught_active),
                "seconds": round(clock() - started, 2),
            }
        yield accounts


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


@dataclass
class CoursePosts:
    posts: Counter[tuple[str, str]] = field(default_factory=Counter)
    timestamps: Counter[str] = field(default_factory=Counter)
    recent: Counter[str] = field(default_factory=Counter)
    seconds: Counter[str] = field(default_factory=Counter)


def _count_timestamps(item: dict[str, Any], state: str, now: datetime, result: CoursePosts) -> None:
    parsed = {}
    for key, name in (("creationTime", "creation_time"), ("scheduledTime", "scheduled_time"),
                      ("updateTime", "update_time")):
        parsed[key] = parse_time(item.get(key))
        if parsed[key] is not None:
            result.timestamps[f"with_{name}"] += 1
        elif key in item:
            result.timestamps["unreadable_timestamps"] += 1
    created, scheduled = parsed["creationTime"], parsed["scheduledTime"]
    if created is not None and scheduled is not None:
        gap = (scheduled - created).total_seconds()
        if abs(gap) < 60:
            result.timestamps["scheduled_same_minute"] += 1
        elif gap > 0:
            result.timestamps["scheduled_after_creation"] += 1
        else:
            result.timestamps["scheduled_before_creation"] += 1
    if state == "PUBLISHED" and created is not None:
        if created >= now - timedelta(days=7):
            result.recent["last_7_days"] += 1
        if created >= now - timedelta(days=30):
            result.recent["last_30_days"] += 1


def read_course_posts(
    api: ClassroomApi, course_id: str, *, include_drafts: bool, now: datetime,
    clock: Callable[[], float],
) -> CoursePosts:
    result = CoursePosts()
    states = ["PUBLISHED", "DRAFT"] if include_drafts else ["PUBLISHED"]
    for post_type in POST_TYPES:
        started = clock()
        params = {
            post_type.state_parameter: states,
            "fields": f"nextPageToken,{post_type.result_key}({POST_FIELDS})",
        }
        path = f"courses/{course_id}/{post_type.path}"
        for item in api.items(path, params, post_type.result_key):
            if text_of(item, "id") is None or item.get("courseId", course_id) != course_id:
                raise ReadFailed("invalid")
            state = text_of(item, "state") or "UNSPECIFIED"
            result.posts[(post_type.kind, state)] += 1
            _count_timestamps(item, state, now, result)
        result.seconds[post_type.kind] += clock() - started
    return result


@dataclass
class Measurement:
    """Reads every unique active course once and returns the run status and its counts."""

    access_token: Callable[[int], Secret]
    transport: httpx.BaseTransport | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(UTC)

    def run(self, accounts: Sequence[int]) -> tuple[str, dict[str, Any]]:
        started = self.clock()
        now = self.now()
        stats = RequestStats()
        totals = CoursePosts()
        failed: dict[str, str] = {}
        with open_accounts(
            accounts, self.access_token, stats, transport=self.transport, sleep=self.sleep, clock=self.clock,
        ) as opened:
            # A teaching account also sees drafts, so they can be counted.
            readers = opened.readers()
            for course_id in sorted(readers):

                def read(number: int) -> CoursePosts:
                    return read_course_posts(
                        opened.apis[number], course_id,
                        include_drafts=course_id in opened.listings[number].taught_active,
                        now=now, clock=self.clock,
                    )

                try:
                    result = opened.read(readers[course_id], read)
                except ReadFailed as error:
                    failed[course_id] = error.reason
                    continue
                for name in ("posts", "timestamps", "recent", "seconds"):
                    getattr(totals, name).update(getattr(result, name))

        if not opened.listings:
            status = "failed"
        elif len(opened.listings) < len(accounts) or failed:
            status = "partial"
        else:
            status = "succeeded"

        posts = {
            post_type.kind: dict(sorted(
                (state, count) for (kind, state), count in totals.posts.items() if kind == post_type.kind
            ))
            for post_type in POST_TYPES
        }
        counts = {
            "accounts": opened.report,
            "courses": {
                "unique_active": len(readers),
                "read": len(readers) - len(failed),
                "unreadable": len(failed),
                "unreadable_by_reason": dict(sorted(Counter(failed.values()).items())),
                "visible_to_accounts": {
                    str(size): total
                    for size, total in sorted(Counter(len(n) for n in readers.values()).items())
                },
            },
            "posts": posts,
            "timestamps": dict(sorted(totals.timestamps.items())),
            "recent_published": {
                "last_7_days": totals.recent["last_7_days"],
                "last_30_days": totals.recent["last_30_days"],
            },
            "seconds": {
                "total": round(self.clock() - started, 2),
                "per_post_type": {k: round(v, 2) for k, v in sorted(totals.seconds.items())},
            },
            "requests": stats.counts(),
            # Kept only in the local database for follow-up. The report never prints them.
            "failed_courses": dict(sorted(failed.items())),
        }
        return status, counts


def record_run(
    sessions: sessionmaker[Session], kind: str, work: Callable[[], tuple[str, dict[str, Any]]],
) -> tuple[int, str, dict[str, Any]]:
    """Record a running sync_run row, then its final status and counts."""
    with sessions.begin() as session:
        run = SyncRun(kind=kind, status="running")
        session.add(run)
        session.flush()
        run_id = run.id
    try:
        status, counts = work()
    except BaseException:
        with sessions.begin() as session:
            session.execute(
                update(SyncRun).where(SyncRun.id == run_id).values(status="failed", finished_at=func.now())
            )
        raise
    with sessions.begin() as session:
        session.execute(
            update(SyncRun).where(SyncRun.id == run_id)
            .values(status=status, counts=counts, finished_at=func.now())
        )
    return run_id, status, counts


def listed(values: dict[str, Any]) -> str:
    return ", ".join(f"{key} {value}" for key, value in values.items()) or "none"


def account_lines(accounts: dict[str, dict[str, Any]]) -> list[str]:
    lines = []
    for number, account in accounts.items():
        if account["status"] != "read":
            reason = f" ({account['reason']})" if "reason" in account else ""
            lines.append(f"Account {number}: {account['status']}{reason}")
            continue
        lines.append(
            f"Account {number}: {sum(account['courses_by_state'].values())} courses "
            f"({listed(account['courses_by_state'])}), {account['taught_active']} taught and active, "
            f"{account['seconds']} s"
        )
    return lines


def request_line(requests: dict[str, Any]) -> str:
    return (
        f"Requests: {requests['total']}, retries {requests['retries']}, by status: {listed(requests['by_status'])}"
    )


def report_lines(status: str, counts: dict[str, Any]) -> list[str]:
    """Counts and durations only. Course IDs are never printed."""
    lines = [f"Run status: {status}", *account_lines(counts["accounts"])]
    courses = counts["courses"]
    lines.append(
        f"Unique active courses: {courses['unique_active']}, read {courses['read']}, "
        f"unreadable {courses['unreadable']}"
    )
    visible = ", ".join(
        f"{total} seen by {size} account{'s' if size != '1' else ''}"
        for size, total in courses["visible_to_accounts"].items()
    )
    lines.append(f"  Courses by account overlap: {visible or 'none'}")
    if courses["unreadable"]:
        lines.append(f"  Unreadable by reason: {listed(courses['unreadable_by_reason'])}")
    for kind, states in counts["posts"].items():
        lines.append(f"Posts, {kind}: {listed(states)}")
    lines.append(f"Timestamps: {listed(counts['timestamps'])}")
    recent = counts["recent_published"]
    lines.append(
        f"Published posts created in the last 7 days: {recent['last_7_days']}, "
        f"last 30 days: {recent['last_30_days']}"
    )
    seconds = counts["seconds"]
    lines.append(f"Duration: {seconds['total']} s ({listed(seconds['per_post_type'])})")
    lines.append(request_line(counts["requests"]))
    return lines


def main(argv: Sequence[str] | None = None, output: TextIO = stdout) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--accounts", type=int, nargs="+", choices=ACCOUNT_NUMBERS, default=list(ACCOUNT_NUMBERS),
    )
    args = parser.parse_args(argv)
    linking = reader_linking_from_environment()
    if linking is None:
        print("Set ADMIN_SETUP_KEY to read the linked reader accounts.", file=output)
        return 2
    accounts = sorted(set(args.accounts))
    run_id, status, counts = record_run(
        linking.sessions, "measurement", lambda: Measurement(linking.access_token).run(accounts))
    print(f"sync_run {run_id}", file=output)
    for line in report_lines(status, counts):
        print(line, file=output)
    return 0 if status == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
