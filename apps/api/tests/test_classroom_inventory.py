import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import httpx

from app.classroom_inventory import (
    Course, InventoryError, collect_inventory, merge_courses, read_courses, write_inventory,
)


class ClassroomInventoryTests(TestCase):
    def test_reads_all_pages_and_requests_only_course_metadata(self):
        calls = []

        def handle(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "classroom.googleapis.com")
            self.assertEqual(request.url.path, "/v1/courses")
            self.assertEqual(request.headers["Authorization"], "Bearer fake-token")
            self.assertEqual(request.url.params["fields"], "nextPageToken,courses(id,name,section,courseState)")
            self.assertEqual(request.url.params["courseStates"], "ACTIVE")
            page = request.url.params.get("pageToken")
            calls.append(page)
            if page is None:
                return httpx.Response(200, json={
                    "courses": [{"id": "1234", "name": "Mathematics", "section": "A", "courseState": "ACTIVE"}],
                    "nextPageToken": "second",
                })
            return httpx.Response(200, json={"courses": [{"id": "5678"}]})

        courses = read_courses("fake-token", active_only=True, transport=httpx.MockTransport(handle))
        self.assertEqual(calls, [None, "second"])
        self.assertEqual(courses, [Course("1234", "Mathematics", "A", "ACTIVE"), Course("5678", "", "", "")])

    def test_repeated_page_token_fails(self):
        def handle(request):
            self.assertNotIn("courseStates", request.url.params)
            return httpx.Response(200, json={"nextPageToken": "same"})

        with self.assertRaisesRegex(InventoryError, "pagination"):
            read_courses("fake-token", transport=httpx.MockTransport(handle))

    def test_http_error_does_not_copy_response_body(self):
        transport = httpx.MockTransport(lambda _request: httpx.Response(403, text="private error"))
        with self.assertRaisesRegex(InventoryError, r"^Google Classroom returned HTTP 403\.$"):
            read_courses("fake-token", transport=transport)

    def test_merges_by_id_and_flags_metadata_conflicts(self):
        initial = Course("1234", "History", "A", "ACTIVE")
        updated = Course("1234", "History renamed", "A", "ACTIVE")
        other = Course("5678", "History", "B", "ACTIVE")
        entries = merge_courses([(1, [initial, initial]), (2, [updated, other])])
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].course, initial)
        self.assertEqual(entries[0].accounts, {1, 2})
        self.assertTrue(entries[0].metadata_conflict)
        self.assertEqual(entries[1].course, other)

    def test_writes_pending_rows_and_protects_spreadsheet_cells(self):
        entries = merge_courses([(1, [Course("1234", "=2+2", "+A", "ACTIVE")])])
        with TemporaryDirectory() as directory:
            output = Path(directory) / "inventory.csv"
            write_inventory(output, entries)
            with output.open(encoding="utf-8-sig", newline="") as contents:
                row = next(csv.DictReader(contents))
            self.assertEqual(row["course_name"], "'=2+2")
            self.assertEqual(row["source_section"], "'+A")
            self.assertEqual(row["accessible_accounts"], "1")
            self.assertEqual(row["review_status"], "pending")
            self.assertEqual([row[key] for key in ("grade", "section", "subject")], ["", "", ""])
            with self.assertRaises(FileExistsError):
                write_inventory(output, entries)

    def test_does_not_export_a_partial_inventory(self):
        tokens = iter(("fake-token-1", "fake-token-2"))
        messages = []

        def fetch(token):
            if token == "fake-token-2":
                raise InventoryError("Google Classroom returned HTTP 403.")
            return [Course("1234", "Mathematics", "A", "ACTIVE")]

        with TemporaryDirectory() as directory:
            output = Path(directory) / "inventory.csv"
            status = collect_inventory(
                2, output, read_token=lambda _prompt: next(tokens), fetch_courses=fetch, report=messages.append
            )
            self.assertEqual(status, 1)
            self.assertFalse(output.exists())
        self.assertEqual(messages[-1], "Account 2: Google Classroom returned HTTP 403. No CSV was created.")

    def test_collects_four_accounts_with_one_row_per_course(self):
        course = Course("1234", "Mathematics", "A", "ACTIVE")
        messages = []
        with TemporaryDirectory() as directory:
            output = Path(directory) / "inventory.csv"
            status = collect_inventory(
                4, output, read_token=lambda _prompt: "fake-token",
                fetch_courses=lambda _token: [course], report=messages.append,
            )
            self.assertEqual(status, 0)
            with output.open(encoding="utf-8-sig", newline="") as contents:
                rows = list(csv.DictReader(contents))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["accessible_accounts"], "1|2|3|4")
        self.assertIn("Unique courses: 1. Shared across accounts: 1.", messages)
