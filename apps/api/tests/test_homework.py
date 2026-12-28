import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.homework import AMMAN, HomeworkAnswers, HomeworkAssignment, HomeworkReadError, is_school_day, summary_window
from app.main import create_app


MONDAY = datetime(2026, 12, 21, 12, tzinfo=AMMAN)
MONDAY_WINDOW = (
    datetime(2026, 12, 20, 18, tzinfo=AMMAN),
    datetime(2026, 12, 21, 18, tzinfo=AMMAN),
)
PATH = "/children/child-a/homework"
HEADERS = {"Authorization": "Bearer fake-parent-a"}
ASSIGNMENT = HomeworkAssignment(
    "section-a", "Practice fractions", "https://example.invalid/homework/fractions", MONDAY
)
LISTED = {"title": ASSIGNMENT.title, "source_link": ASSIGNMENT.source_link, "published_on": "2026-12-21", "subjects": []}
OTHER_SECTION = HomeworkAssignment(
    "section-b", "Practice decimals", "https://example.invalid/homework/decimals", MONDAY
)


def march(day, hour=0, minute=0):
    """A time in March 2027, which starts on a Monday."""
    return datetime(2027, 3, day, hour, minute, tzinfo=AMMAN)


def holidays(*days):
    return {date(2027, 3, day) for day in days}


class SummaryWindowTests(unittest.TestCase):
    def test_a_summary_starts_where_the_last_school_day_closed(self):
        monday, thursday = (1, march(1) - timedelta(hours=6), march(1, 18)), (4, march(3, 18), march(5))
        friday, saturday, sunday = (5, march(5), march(6)), (6, march(5), march(7)), (7, march(5), march(7, 18))
        for days_off, cases in (
            ((), ((march(1, 9), monday), (march(2, 8, 59), monday), (march(2, 9), (2, march(1, 18), march(2, 18))),
                  (march(4, 23, 59), thursday), (march(5, 8, 59), thursday), (march(5, 9), friday),
                  (march(6, 8, 59), friday), (march(6, 9), saturday), (march(7, 8, 59), saturday),
                  (march(7, 9), sunday), (march(8, 9), (8, march(7, 18), march(8, 18))))),
            # One day in the middle of the week.
            ((2,), ((march(1, 19), (1, monday[1], march(2))), (march(2, 9), (2, march(2), march(3))),
                    (march(3, 8, 59), (2, march(2), march(3))), (march(3, 9), (3, march(2), march(3, 18))),
                    (march(4, 9), thursday))),
            # The end of one week and the start of the next one.
            ((4, 7, 8), ((march(3, 20), (3, march(2, 18), march(4))), (march(4, 9), (4, march(4), march(5))),
                         (march(6, 9), (6, march(4), march(7))), (march(8, 9), (8, march(4), march(9))),
                         (march(9, 9), (9, march(4), march(9, 18))))),
        ):
            for now, (day, start, end) in cases:
                with self.subTest(now=now, days_off=days_off):
                    self.assertEqual(summary_window(now, holidays(*days_off)), (date(2027, 3, day), start, end))

    def test_every_moment_belongs_to_one_school_day(self):
        for days_off in ((), (1,), (3,), (4,), (7,), (2, 3), (4, 7), (1, 2, 3, 4), (3, 4, 5, 6, 7, 8), (9, 11, 14)):
            with self.subTest(days_off=days_off):
                off = holidays(*days_off)
                windows = [summary_window(march(day, 12), off) for day in range(1, 32)
                           if is_school_day(date(2027, 3, day), off)]
                self.assertGreater(len(windows), 15)
                for (day, start, end), (_, next_start, _) in zip(windows, windows[1:], strict=False):
                    self.assertLess(start, march(day.day))
                    self.assertGreaterEqual(end, march(day.day, 18))
                    self.assertEqual(end, next_start)


class HomeworkAnswerTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch("app.homework.school_now", return_value=MONDAY))
        self.read_assignments = Mock(return_value=[])
        homework = HomeworkAnswers(
            parent_grants={
                "fake-parent-a": {"child-a": "section-a"},
                "fake-parent-b": {"child-b": "section-b"},
            },
            read_assignments=self.read_assignments,
        )
        self.client = self.enterContext(TestClient(create_app(homework=homework)))

    def test_published_homework_includes_title_and_source_link(self):
        self.read_assignments.return_value = [ASSIGNMENT]
        response = self.client.get(PATH, headers=HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["status"], "found")
        self.assertEqual(response.json()["assignments"], [LISTED])
        self.read_assignments.assert_called_once_with("section-a", *MONDAY_WINDOW)

    def test_successful_empty_read_reports_no_published_homework(self):
        response = self.client.get(PATH, headers=HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "status": "empty",
                "message": "No published homework was found for this section for 2026-12-21.",
                "summary_date": "2026-12-21",
                "assignments": [],
                "unverified_subjects": [],
                "updated_at": None,
                "exams": [],
                "announcements": [],
            },
        )

    def test_failed_read_reports_homework_could_not_be_verified(self):
        self.read_assignments.side_effect = HomeworkReadError("Private source error")
        response = self.client.get(PATH, headers=HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "status": "unverified",
                "message": "Homework could not be verified.",
                "summary_date": "2026-12-21",
                "assignments": [],
                "unverified_subjects": [],
                "updated_at": None,
                "exams": [],
                "announcements": [],
            },
        )

    def test_another_sections_assignment_is_excluded_from_the_answer(self):
        self.read_assignments.return_value = [OTHER_SECTION, ASSIGNMENT]
        response = self.client.get(PATH, headers=HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["assignments"], [LISTED])
        self.assertNotIn(OTHER_SECTION.title, response.text)
        self.assertNotIn(OTHER_SECTION.source_link, response.text)
        self.read_assignments.assert_called_once_with("section-a", *MONDAY_WINDOW)

    def test_unpublished_and_earlier_assignments_are_excluded(self):
        self.read_assignments.return_value = [
            HomeworkAssignment("section-a", "Draft", "https://example.invalid/draft", None),
            HomeworkAssignment(
                "section-a", "Earlier", "https://example.invalid/earlier", MONDAY.replace(day=20)
            ),
        ]
        response = self.client.get(PATH, headers=HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "empty")
        self.assertEqual(response.json()["assignments"], [])

    def test_evening_cutoff_and_morning_rollover(self):
        before_cutoff = MONDAY.replace(hour=17, minute=59)
        at_cutoff = MONDAY.replace(hour=18)
        after_cutoff = at_cutoff.replace(minute=15)
        early_tuesday = MONDAY.replace(day=22, hour=1)
        self.read_assignments.return_value = [
            HomeworkAssignment("section-a", title, "/source", instant.astimezone(UTC))
            for title, instant in [
                ("Afternoon", before_cutoff), ("At cutoff", at_cutoff),
                ("Evening", after_cutoff), ("Early morning", early_tuesday),
            ]
        ]
        monday = "2026-12-21"
        tuesday = "2026-12-22"
        afternoon = [("Afternoon", monday)]
        rolled_over = [("At cutoff", monday), ("Evening", monday), ("Early morning", tuesday)]
        for instant, label, expected in [
            (before_cutoff.replace(minute=58), monday, []),
            (before_cutoff, monday, afternoon),
            (at_cutoff, monday, afternoon),
            (after_cutoff, monday, afternoon),
            (early_tuesday.replace(hour=8), monday, afternoon),
            (early_tuesday.replace(hour=8, minute=59, second=59), monday, afternoon),
            (early_tuesday.replace(hour=9), tuesday, rolled_over),
        ]:
            with self.subTest(instant=instant):
                self.clock.return_value = instant
                response = self.client.get(PATH, headers=HEADERS)
                self.assertEqual(response.status_code, 200)
                answer = response.json()
                self.assertEqual(answer["summary_date"], label)
                self.assertEqual(answer["status"], "found" if expected else "empty")
                self.assertIn(label, answer["message"])
                self.assertEqual(
                    [(item["title"], item["published_on"]) for item in answer["assignments"]],
                    expected,
                )
                day = datetime.fromisoformat(label)
                self.read_assignments.assert_called_with(
                    "section-a", at_cutoff.replace(day=day.day - 1), at_cutoff.replace(day=day.day)
                )

    def test_friday_morning_shows_final_thursday_summary(self):
        wednesday_cutoff = datetime(2026, 12, 23, 18, tzinfo=AMMAN)
        friday_start = datetime(2026, 12, 25, tzinfo=AMMAN)
        self.read_assignments.return_value = [
            HomeworkAssignment("section-a", title, "/source", instant)
            for title, instant in [
                ("Wednesday afternoon", wednesday_cutoff.replace(hour=17)),
                ("Thursday noon", datetime(2026, 12, 24, 12, tzinfo=AMMAN)),
                ("Thursday evening", datetime(2026, 12, 24, 19, tzinfo=AMMAN)),
                ("Friday night", friday_start.replace(minute=30)),
            ]
        ]
        thursday = [("Thursday noon", "2026-12-24"), ("Thursday evening", "2026-12-24")]
        for instant, label, window, expected in [
            (friday_start.replace(hour=8), "2026-12-24", (wednesday_cutoff, friday_start), thursday),
            (
                friday_start.replace(hour=8, minute=59, second=59), "2026-12-24",
                (wednesday_cutoff, friday_start), thursday,
            ),
            (
                friday_start.replace(hour=9), "2026-12-25",
                (friday_start, friday_start.replace(day=26)), [("Friday night", "2026-12-25")],
            ),
        ]:
            with self.subTest(instant=instant):
                self.clock.return_value = instant
                answer = self.client.get(PATH, headers=HEADERS).json()
                self.assertEqual(answer["summary_date"], label)
                self.assertEqual(
                    [(item["title"], item["published_on"]) for item in answer["assignments"]],
                    expected,
                )
                self.read_assignments.assert_called_with("section-a", *window)

    def test_unknown_publication_timezone_withholds_partial_answer(self):
        self.read_assignments.return_value = [
            ASSIGNMENT,
            HomeworkAssignment("section-a", "Uncertain time", "/source", MONDAY.replace(tzinfo=None)),
        ]
        answer = self.client.get(PATH, headers=HEADERS).json()
        self.assertEqual(answer["status"], "unverified")
        self.assertEqual(answer["assignments"], [])

    def test_unapproved_child_cannot_trigger_a_read(self):
        response = self.client.get("/children/child-b/homework", headers=HEADERS)

        self.assertEqual(response.status_code, 404)
        self.read_assignments.assert_not_called()

    def test_request_without_valid_bearer_cannot_trigger_a_read(self):
        for headers in ({}, {"Authorization": "Bearer unknown-parent"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.client.get(PATH, headers=headers).status_code, 401)
        self.read_assignments.assert_not_called()

    def test_homework_endpoint_requires_explicit_configuration(self):
        with TestClient(create_app()) as client:
            self.assertEqual(client.get(PATH, headers=HEADERS).status_code, 404)
