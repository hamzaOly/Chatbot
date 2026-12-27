import io
import itertools
import json
import os
import re
from datetime import UTC, datetime
from unittest import TestCase
from unittest.mock import patch

import httpx
from sqlalchemy import select

from app.crypto import Secret
from app.models import SyncRun
from app.reader_accounts import ReconnectRequired
from app.sync_measure import (
    COURSE_FIELDS, POST_FIELDS, TAUGHT_FIELDS, Measurement, main, record_run, report_lines,
)
from db_support import MigratedDatabaseCase


NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
RESULT_KEYS = {
    "announcements": "announcements",
    "courseWork": "courseWork",
    "courseWorkMaterials": "courseWorkMaterial",
}


def requested(request, items):
    """Like Google, return only the fields that the request names."""
    names = re.search(r"\((.*)\)", request.url.params["fields"])[1].split(",")
    return [{name: item[name] for name in names if name in item} for item in items]


class FakeClassroom:
    """Simulates the Classroom list endpoints for several synthetic accounts."""

    def __init__(self):
        self.courses = {}
        self.taught = {}
        self.posts = {}
        self.overrides = {}
        self.requests = []

    def __call__(self, request):
        token = request.headers["Authorization"].removeprefix("Bearer ")
        path = request.url.path.removeprefix("/v1/")
        self.requests.append((token, path, request.url.params))
        override = self.overrides.get((token, path))
        if override is not None:
            return override(request)
        if path == "courses":
            if request.url.params.get("teacherId") == "me":
                return httpx.Response(200, json={"courses": [{"id": i} for i in self.taught.get(token, [])]})
            return httpx.Response(200, json={"courses": requested(request, self.courses.get(token, []))})
        _, course_id, collection = path.split("/")
        pages = self.posts.get((course_id, collection), [[]])
        index = int(request.url.params.get("pageToken", "0"))
        body = {RESULT_KEYS[collection]: requested(request, pages[index])}
        if index + 1 < len(pages):
            body["nextPageToken"] = str(index + 1)
        return httpx.Response(200, json=body)

    def post_requests(self, course_id):
        return [(token, path, params) for token, path, params in self.requests
                if path.startswith(f"courses/{course_id}/")]


def tokens(failing=()):
    def access_token(number):
        if number in failing:
            raise ReconnectRequired(number)
        return Secret(f"token-{number}")
    return access_token


class SyncMeasureTests(TestCase):
    def setUp(self):
        self.google = FakeClassroom()
        self.sleeps = []

    def measure(self, accounts=(1, 2), failing=()):
        measurement = Measurement(
            tokens(failing), transport=httpx.MockTransport(self.google),
            sleep=self.sleeps.append, clock=itertools.count().__next__, now=lambda: NOW,
        )
        return measurement.run(list(accounts))

    def test_requests_only_metadata_and_counts_without_post_text(self):
        self.google.courses = {
            "token-1": [{"id": "c100", "courseState": "ACTIVE", "name": "Secret course name"},
                        {"id": "c200", "courseState": "ARCHIVED"}],
            "token-2": [{"id": "c100", "courseState": "ACTIVE"}, {"id": "c300", "courseState": "ACTIVE"}],
        }
        self.google.taught = {"token-2": ["c100"]}
        self.google.posts = {
            ("c100", "announcements"): [[
                {"id": "a1", "courseId": "c100", "state": "PUBLISHED", "text": "Secret text",
                 "alternateLink": "https://classroom.google.com/secret",
                 "creationTime": "2026-12-24T08:00:00.123Z", "updateTime": "2026-12-24T08:00:00Z"},
                {"id": "a2", "courseId": "c100", "state": "DRAFT",
                 "creationTime": "2026-12-25T10:00:00Z", "scheduledTime": "2026-12-27T05:00:00Z"},
            ]],
            ("c100", "courseWork"): [[
                {"id": "w1", "courseId": "c100", "state": "PUBLISHED", "title": "Secret title",
                 "creationTime": "2026-12-01T08:00:00Z", "scheduledTime": "2026-12-01T08:00:30Z"},
            ]],
            ("c300", "courseWorkMaterials"): [[
                {"id": "m1", "courseId": "c300", "state": "PUBLISHED", "creationTime": "2026-10-01T08:00:00Z"},
            ]],
        }

        status, counts = self.measure()

        self.assertEqual(status, "succeeded")
        self.assertEqual(counts["accounts"]["1"]["courses_by_state"], {"ACTIVE": 1, "ARCHIVED": 1})
        self.assertEqual(counts["accounts"]["2"]["taught_active"], 1)
        self.assertEqual(counts["courses"], {
            "unique_active": 2, "read": 2, "unreadable": 0, "unreadable_by_reason": {},
            "visible_to_accounts": {"1": 1, "2": 1},
        })
        self.assertEqual(counts["posts"], {
            "announcement": {"DRAFT": 1, "PUBLISHED": 1},
            "coursework": {"PUBLISHED": 1},
            "material": {"PUBLISHED": 1},
        })
        self.assertEqual(counts["timestamps"], {
            "scheduled_after_creation": 1, "scheduled_same_minute": 1,
            "with_creation_time": 4, "with_scheduled_time": 2, "with_update_time": 1,
        })
        self.assertEqual(counts["recent_published"], {"last_7_days": 1, "last_30_days": 2})
        self.assertEqual(counts["failed_courses"], {})

        # Every request names its fields, so Google never sends post text.
        for token, path, params in self.google.requests:
            if path == "courses":
                expected = TAUGHT_FIELDS if params.get("teacherId") == "me" else COURSE_FIELDS
            else:
                expected = f"nextPageToken,{RESULT_KEYS[path.split('/')[2]]}({POST_FIELDS})"
            self.assertEqual(params["fields"], expected)

        # The shared course is read once, through the account that teaches it, with drafts.
        c100 = self.google.post_requests("c100")
        self.assertEqual(len(c100), 3)
        self.assertEqual({token for token, _, _ in c100}, {"token-2"})
        self.assertEqual(c100[0][2].get_list("announcementStates"), ["PUBLISHED", "DRAFT"])
        c300 = self.google.post_requests("c300")
        self.assertEqual(c300[1][2].get_list("courseWorkStates"), ["PUBLISHED"])

        stored = json.dumps(counts)
        for secret in ("Secret", "classroom.google.com", "token-"):
            self.assertNotIn(secret, stored)

    def test_follows_pages_and_stops_on_a_repeated_page_token(self):
        self.google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"},
                                           {"id": "c400", "courseState": "ACTIVE"}]}
        self.google.posts = {("c100", "announcements"): [
            [{"id": "a1", "courseId": "c100", "state": "PUBLISHED"}],
            [{"id": "a2", "courseId": "c100", "state": "PUBLISHED"}],
        ]}
        self.google.overrides[("token-1", "courses/c400/announcements")] = (
            lambda request: httpx.Response(200, json={"announcements": [], "nextPageToken": "same"})
        )

        status, counts = self.measure(accounts=[1])

        self.assertEqual(status, "partial")
        self.assertEqual(counts["posts"]["announcement"], {"PUBLISHED": 2})
        self.assertEqual(counts["courses"]["unreadable_by_reason"], {"pagination": 1})
        self.assertEqual(counts["failed_courses"], {"c400": "pagination"})

    def test_tries_the_next_account_after_403_or_404(self):
        self.google.courses = {
            account: [{"id": "c100", "courseState": "ACTIVE"}] for account in ("token-1", "token-2")
        }
        self.google.posts = {("c100", "courseWork"): [[{"id": "w1", "courseId": "c100", "state": "PUBLISHED"}]]}
        self.google.overrides[("token-1", "courses/c100/announcements")] = lambda request: httpx.Response(403)

        status, counts = self.measure()

        self.assertEqual(status, "succeeded")
        self.assertEqual(counts["courses"]["read"], 1)
        self.assertEqual(counts["posts"]["coursework"], {"PUBLISHED": 1})
        self.assertEqual(counts["requests"]["by_status"]["403"], 1)
        self.assertNotIn(("token-1", "courses/c100/courseWork"),
                         [(token, path) for token, path, _ in self.google.requests])

    def test_course_that_no_account_can_read_is_reported(self):
        self.google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"}]}
        self.google.overrides[("token-1", "courses/c100/announcements")] = lambda request: httpx.Response(404)

        status, counts = self.measure(accounts=[1])

        self.assertEqual(status, "partial")
        self.assertEqual(counts["courses"]["unreadable"], 1)
        self.assertEqual(counts["failed_courses"], {"c100": "404"})

    def test_retries_honor_retry_after_and_stop_after_four(self):
        replies = iter([httpx.Response(429, headers={"Retry-After": "3"}),
                        httpx.Response(429, headers={"Retry-After": "600"})])
        self.google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"}]}
        self.google.overrides[("token-1", "courses")] = lambda request: next(
            replies, httpx.Response(200, json={"courses": [{"id": "c100", "courseState": "ACTIVE"}]})
        )
        self.google.overrides[("token-1", "courses/c100/announcements")] = lambda request: httpx.Response(503)

        status, counts = self.measure(accounts=[1])

        self.assertEqual(self.sleeps, [3, 60, 1, 2, 4, 8])
        self.assertEqual(status, "partial")
        self.assertEqual(counts["failed_courses"], {"c100": "503"})
        self.assertEqual(counts["requests"]["retries"], 6)
        self.assertEqual(counts["requests"]["by_status"]["503"], 5)

    def test_network_errors_are_retried_then_reported(self):
        def unreachable(request):
            raise httpx.ConnectError("unreachable")

        self.google.overrides[("token-1", "courses")] = unreachable

        status, counts = self.measure(accounts=[1])

        self.assertEqual(status, "failed")
        self.assertEqual(counts["accounts"]["1"], {"status": "failed", "reason": "network"})
        self.assertEqual(self.sleeps, [1, 2, 4, 8])

    def test_account_needing_reconnection_does_not_stop_the_others(self):
        self.google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"}]}

        status, counts = self.measure(accounts=[1, 2], failing={2})

        self.assertEqual(status, "partial")
        self.assertEqual(counts["accounts"]["2"], {"status": "reconnect_required"})
        self.assertEqual(counts["courses"]["read"], 1)
        self.assertFalse([r for r in self.google.requests if r[0] == "token-2"])

        status, counts = self.measure(accounts=[1, 2], failing={1, 2})
        self.assertEqual(status, "failed")

    def test_post_from_another_course_fails_that_course(self):
        self.google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"}]}
        self.google.posts = {("c100", "announcements"): [[{"id": "a1", "courseId": "c999", "state": "PUBLISHED"}]]}

        status, counts = self.measure(accounts=[1])

        self.assertEqual(status, "partial")
        self.assertEqual(counts["failed_courses"], {"c100": "invalid"})

    def test_report_prints_counts_but_never_course_ids(self):
        self.google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"},
                                           {"id": "c555", "courseState": "ACTIVE"}]}
        self.google.overrides[("token-1", "courses/c555/announcements")] = lambda request: httpx.Response(404)

        status, counts = self.measure(accounts=[1], failing=())
        text = "\n".join(report_lines(status, counts))

        self.assertIn("Unique active courses: 2, read 1, unreadable 1", text)
        self.assertIn("Unreadable by reason: 404 1", text)
        self.assertIn("Courses by account overlap: 2 seen by 1 account", text)
        for course_id in ("c100", "c555"):
            self.assertNotIn(course_id, text)

    def test_command_requires_the_admin_key(self):
        output = io.StringIO()
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(main([], output), 2)
        self.assertIn("ADMIN_SETUP_KEY", output.getvalue())


class StoredMeasurementTests(MigratedDatabaseCase):
    def test_stores_final_status_and_counts(self):
        google = FakeClassroom()
        google.courses = {"token-1": [{"id": "c100", "courseState": "ACTIVE"}]}
        measurement = Measurement(tokens(), transport=httpx.MockTransport(google), now=lambda: NOW)

        run_id, status, counts = record_run(self.sessions, "measurement", lambda: measurement.run([1]))

        with self.sessions() as session:
            run = session.get(SyncRun, run_id)
            self.assertEqual((run.kind, run.status), ("measurement", "succeeded"))
            self.assertEqual(run.counts["courses"]["read"], 1)
            self.assertEqual(run.counts, counts)
            self.assertIsNotNone(run.finished_at)

    def test_interrupted_run_is_marked_failed(self):
        def interrupted():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            record_run(self.sessions, "posts", interrupted)

        with self.sessions() as session:
            run = session.scalars(select(SyncRun)).one()
            self.assertEqual((run.kind, run.status), ("posts", "failed"))
            self.assertEqual(run.counts, {})
            self.assertIsNotNone(run.finished_at)
