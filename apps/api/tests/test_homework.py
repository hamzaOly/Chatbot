import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.homework import (
    AMMAN, MAX_WEEKS, HomeworkAnswers, HomeworkAssignment, HomeworkReadError, Week, is_school_day, school_weeks,
    summary_day, summary_end, summary_start, summary_window, week_summary,
)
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
LISTED = {"title": ASSIGNMENT.title, "source_link": ASSIGNMENT.source_link, "published_on": "2026-12-21",
          "summary_date": "2026-12-21", "subjects": []}
OTHER_SECTION = HomeworkAssignment(
    "section-b", "Practice decimals", "https://example.invalid/homework/decimals", MONDAY
)


def march(day, hour=0, minute=0):
    """A time in March 2027, which starts on a Monday."""
    return datetime(2027, 3, day, hour, minute, tzinfo=AMMAN)


def holidays(*days):
    return {date(2027, 3, day) for day in days}


HOLIDAYS = ((), (1,), (3,), (4,), (7,), (2, 3), (4, 7), (1, 2, 3, 4), (3, 4, 5, 6, 7, 8), (9, 11, 14))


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
        for days_off in HOLIDAYS:
            with self.subTest(days_off=days_off):
                off = holidays(*days_off)
                windows = [summary_window(march(day, 12), off) for day in range(1, 32)
                           if is_school_day(date(2027, 3, day), off)]
                self.assertGreater(len(windows), 15)
                for (day, start, end), (_, next_start, _) in zip(windows, windows[1:], strict=False):
                    self.assertLess(start, march(day.day))
                    self.assertGreaterEqual(end, march(day.day, 18))
                    self.assertEqual(end, next_start)
                for day, start, end in windows:
                    for moment in (start, march(day.day, 12), end - timedelta(minutes=1)):
                        self.assertEqual(summary_day(moment, date(2027, 3, 31), off), day)


class WeekSummaryTests(unittest.TestCase):
    def test_a_week_starts_on_the_sunday_of_the_last_finished_school_day(self):
        # Day 0 is Sunday 28 February.
        this_week, next_week = march(1) - timedelta(days=3), march(5)
        for days_off, cases in (
            ((), ((1, 0, 1, this_week), (3, 0, 3, this_week), (5, 0, 4, this_week), (6, 0, 4, this_week),
                  (7, 0, 7, this_week), (8, 7, 8, next_week), (12, 7, 11, next_week))),
            ((4,), ((3, 0, 3, this_week), (4, 0, 3, this_week), (5, 0, 3, this_week), (8, 7, 8, march(4)))),
            # Only the Sunday had school before this day off.
            ((8,), ((8, 7, 7, next_week), (9, 7, 9, next_week))),
            # A holiday can hide the start of a week, or a whole one.
            ((4, 7, 8), ((8, 0, 3, this_week), (9, 0, 9, this_week), (10, 7, 10, march(4)))),
            ((7, 8, 9, 10, 11), ((10, 0, 4, this_week), (13, 0, 4, this_week), (14, 0, 14, this_week),
                                 (15, 14, 15, next_week))),
        ):
            for day, first, last, start in cases:
                with self.subTest(day=day, days_off=days_off):
                    week = Week(*(date(2027, 2, 28) + timedelta(days=number) for number in (first, last)))
                    self.assertEqual(week_summary(date(2027, 3, day), holidays(*days_off)), (week, start))

    def test_a_week_has_everything_from_the_answer_of_its_day(self):
        for days_off in HOLIDAYS:
            off = holidays(*days_off)
            for number in range(1, 32):
                with self.subTest(days_off=days_off, day=number):
                    day, start, end = summary_window(march(number, 12), off)
                    week, week_start = week_summary(day, off)
                    self.assertLessEqual(week_start, start)
                    # No school day is cut in two, so its posts are complete.
                    self.assertGreaterEqual(summary_day(week_start, day, off), week.first)
                    self.assertLess(summary_day(week_start - timedelta(minutes=1), day, off), week.first)
                    # Posts after the last school day keep their own day, which makes them new.
                    self.assertEqual(summary_day(end - timedelta(minutes=1), day, off), day)

    def test_a_post_of_a_day_off_moves_to_the_next_school_day_when_it_comes(self):
        thursday_evening, friday, holiday = march(4, 19), march(5, 10), march(7, 10)
        for until, off, expected in (
            (4, (), (4, None, None)), (6, (), (4, 5, None)), (7, (), (4, 7, 7)), (7, (7,), (4, 5, 7)),
            (8, (7,), (4, 8, 8)), (6, (4,), (4, 5, None)), (7, (4,), (7, 7, 7)),
        ):
            for published_at, day in zip((thursday_evening, friday, holiday), expected, strict=True):
                if day is not None:
                    with self.subTest(until=until, off=off, published_at=published_at):
                        self.assertEqual(summary_day(published_at, date(2027, 3, until), holidays(*off)),
                                         date(2027, 3, day))


class SchoolWeekTests(unittest.TestCase):
    def test_the_weeks_go_back_to_the_one_with_the_first_day(self):
        for first_day, day, days_off, weeks in (
            (1, 15, (), ((14, 15), (7, 11), (0, 4))), (1, 13, (), ((7, 11), (0, 4))), (7, 14, (), ((14, 14), (7, 11))),
            (4, 9, (), ((7, 9), (0, 4))), (5, 9, (), ((7, 9),)), (9, 9, (), ((7, 9),)), (10, 9, (), ()),
            # A holiday shortens a week, and a week without school is left out.
            (1, 15, (4, 11, 14), ((14, 15), (7, 10), (0, 3))), (1, 14, (11, 14), ((7, 10), (0, 4))),
            (1, 15, (7, 8, 9, 10, 11), ((14, 15), (0, 4))), (1, 10, (7, 8, 9, 10, 11), ((0, 4),)),
        ):
            with self.subTest(first_day=first_day, day=day, days_off=days_off):
                self.assertEqual(
                    school_weeks(date(2027, 3, first_day), date(2027, 3, day), holidays(*days_off)),
                    [Week(*(date(2027, 2, 28) + timedelta(days=number) for number in week)) for week in weeks])

    def test_every_moment_belongs_to_one_week(self):
        for days_off in HOLIDAYS:
            off = holidays(*days_off)
            for number in range(1, 32):
                weeks = school_weeks(date(2027, 2, 28), date(2027, 3, number), off)
                with self.subTest(days_off=days_off, day=number):
                    for later, earlier in zip(weeks, weeks[1:], strict=False):
                        self.assertEqual(summary_start(later.first, off), summary_end(earlier.last, off))
                    # The latest week is the one that families see, except on the first school day of a week.
                    shown, start = week_summary(date(2027, 3, number), off)
                    self.assertIn(shown.first, [week.first for week in weeks[:2]])
                    self.assertEqual((weeks[0].last, start), (shown.last, summary_start(shown.first, off)))

    def test_a_wrong_year_does_not_make_an_endless_list(self):
        weeks = school_weeks(date(1, 1, 1), date(2027, 3, 1), set())
        self.assertEqual((len(weeks), weeks[0]), (MAX_WEEKS, Week(date(2027, 2, 28), date(2027, 3, 1))))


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
                "week": None,
                "holiday": None,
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
                "week": None,
                "holiday": None,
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
