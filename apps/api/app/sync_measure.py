"""Measure one read-only pass over the reader accounts' Classroom courses, keeping counts only.

Every request names the fields it needs, so Google returns no post text, titles, links,
or course names. The figures are stored in one sync_run row and printed as counts.
"""

import argparse
import re
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack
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
COURSE_ID = re.compile(r"[A-Za-z0-9_-]+")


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


def _text(item: dict[str, Any], key: str) -> str | None:
    value = item.get(key)
    return value if isinstance(value, str) and value.strip() else None


def _course_id(item: dict[str, Any]) -> str:
    course_id = _text(item, "id")
    if course_id is None or not COURSE_ID.fullmatch(course_id):
        raise ReadFailed("invalid")
    return course_id


@dataclass
class AccountCourses:
    states: dict[str, str]
    taught_active: set[str]


def list_courses(api: ClassroomApi) -> AccountCourses:
    states = {
        _course_id(item): _text(item, "courseState") or "UNSPECIFIED"
        for item in api.items("courses", {"fields": COURSE_FIELDS}, "courses")
    }
    taught = {
        _course_id(item)
        for item in api.items(
            "courses", {"teacherId": "me", "courseStates": "ACTIVE", "fields": TAUGHT_FIELDS}, "courses"
        )
    }
    return AccountCourses(states, taught)


def _parse_time(value: Any) -> datetime | None:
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
        parsed[key] = _parse_time(item.get(key))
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
            if _text(item, "id") is None or item.get("courseId", course_id) != course_id:
                raise ReadFailed("invalid")
            state = _text(item, "state") or "UNSPECIFIED"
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
        account_report: dict[str, dict[str, Any]] = {}
        listings: dict[int, AccountCourses] = {}
        apis: dict[int, ClassroomApi] = {}

        with ExitStack() as stack:
            for number in accounts:
                account_started = self.clock()
                try:
                    token = self.access_token(number).value
                except ReconnectRequired:
                    account_report[str(number)] = {"status": "reconnect_required"}
                    continue
                except OAuthError:
                    account_report[str(number)] = {"status": "token_failed"}
                    continue
                client = stack.enter_context(httpx.Client(
                    base_url=BASE_URL, headers={"Authorization": f"Bearer {token}"},
                    transport=self.transport, timeout=15.0,
                ))
                del token
                api = ClassroomApi(client, stats, self.sleep)
                try:
                    listing = list_courses(api)
                except ReadFailed as error:
                    account_report[str(number)] = {"status": "failed", "reason": error.reason}
                    continue
                listings[number] = listing
                apis[number] = api
                account_report[str(number)] = {
                    "status": "read",
                    "courses_by_state": dict(sorted(Counter(listing.states.values()).items())),
                    "taught_active": len(listing.taught_active),
                    "seconds": round(self.clock() - account_started, 2),
                }

            # Each active course is read through an account that teaches it when there is one,
            # so drafts can be counted. Otherwise the accounts are tried in the given order.
            readers: dict[str, list[int]] = {}
            for number, listing in listings.items():
                for course_id, state in listing.states.items():
                    if state == "ACTIVE":
                        readers.setdefault(course_id, []).append(number)
            for course_id, numbers in readers.items():
                numbers.sort(key=lambda n: course_id not in listings[n].taught_active)

            totals = CoursePosts()
            failed: dict[str, str] = {}
            for course_id in sorted(readers):
                reason = None
                for number in readers[course_id]:
                    try:
                        result = read_course_posts(
                            apis[number], course_id,
                            include_drafts=course_id in listings[number].taught_active,
                            now=now, clock=self.clock,
                        )
                    except ReadFailed as error:
                        reason = error.reason
                        if reason in FALLBACK_REASONS:
                            continue
                        break
                    reason = None
                    for name in ("posts", "timestamps", "recent", "seconds"):
                        getattr(totals, name).update(getattr(result, name))
                    break
                if reason is not None:
                    failed[course_id] = reason

        if not listings:
            status = "failed"
        elif len(listings) < len(accounts) or failed:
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
            "accounts": account_report,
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
            "requests": {
                "total": stats.total,
                "retries": stats.retries,
                "by_status": dict(sorted(stats.by_status.items())),
            },
            # Kept only in the local database for follow-up. The report never prints them.
            "failed_courses": dict(sorted(failed.items())),
        }
        return status, counts


def measure_and_store(
    measurement: Measurement, sessions: sessionmaker[Session], accounts: Sequence[int]
) -> tuple[int, str, dict[str, Any]]:
    """Record a running sync_run row, then its final status and counts."""
    with sessions.begin() as session:
        run = SyncRun(status="running")
        session.add(run)
        session.flush()
        run_id = run.id
    try:
        status, counts = measurement.run(accounts)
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


def report_lines(status: str, counts: dict[str, Any]) -> list[str]:
    """Counts and durations only. Course IDs are never printed."""

    def listed(values: dict[str, Any]) -> str:
        return ", ".join(f"{key} {value}" for key, value in values.items()) or "none"

    lines = [f"Run status: {status}"]
    for number, account in counts["accounts"].items():
        if account["status"] != "read":
            reason = f" ({account['reason']})" if "reason" in account else ""
            lines.append(f"Account {number}: {account['status']}{reason}")
            continue
        lines.append(
            f"Account {number}: {sum(account['courses_by_state'].values())} courses "
            f"({listed(account['courses_by_state'])}), {account['taught_active']} taught and active, "
            f"{account['seconds']} s"
        )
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
    requests = counts["requests"]
    lines.append(
        f"Requests: {requests['total']}, retries {requests['retries']}, "
        f"by status: {listed(requests['by_status'])}"
    )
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
    run_id, status, counts = measure_and_store(
        Measurement(linking.access_token), linking.sessions, sorted(set(args.accounts))
    )
    print(f"sync_run {run_id}", file=output)
    for line in report_lines(status, counts):
        print(line, file=output)
    return 0 if status == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
