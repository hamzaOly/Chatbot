from datetime import date, timedelta

from sqlalchemy import func, select

from app.homework import summary_window
from app.models import AuditEvent, ClassPost, Section
from app.student_list import ListedStudent
from test_classes import row
from test_families import OMAR, STUDENTS
from test_posts import StoredPostCase, at

TOPICS = ("lessons", "homework", "exams", "announcements")
FIRST_WEEK, SECOND_WEEK = "2027-02-28", "2027-03-07"


class ArchiveTests(StoredPostCase):
    def setUp(self):
        super().setUp()
        self.section, self.seventh = (item["section_id"] for item in self.choices()["sections"])

    def choices(self, now=None):
        self.now = now or self.now
        reply = self.client.get("/admin/archive")
        self.assertEqual((reply.status_code, reply.headers["cache-control"]), (200, "no-store"), reply.text)
        return reply.json()

    def request(self, first, section=None, now=None):
        self.now = now or self.now
        reply = self.client.get(f"/admin/archive/{section or self.section}/{first}")
        self.assertEqual(reply.headers["cache-control"], "no-store")
        return reply

    def week(self, first, **values):
        reply = self.request(first, **values)
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def titles(self, first, **values):
        found = self.week(first, **values)
        return {topic: [item["title"] for item in found[topic]] for topic in TOPICS if found[topic]}

    def test_the_choices_are_the_sections_with_classes_and_the_weeks_of_the_term(self):
        found = self.choices(at(9, 11))
        # The first grade has students and no classes. The other sections are in the school's order.
        self.assertEqual([(item["grade"], item["section"]) for item in found["sections"]], [("5", "B"), ("7", "A")])
        self.assertEqual([(item["first"], item["last"]) for item in found["weeks"]], [
            (SECOND_WEEK, "2027-03-09"), (FIRST_WEEK, "2027-03-04"), ("2027-02-21", "2027-02-25"),
            ("2027-02-14", "2027-02-18"), ("2027-02-07", "2027-02-11"), ("2027-01-31", "2027-02-04")])
        self.load([*STUDENTS, *(ListedStudent(grade, "A", f"{OMAR} {grade}") for grade in ("10", "KG2"))])
        self.save(*(row(grade, "A", "Math", f"fake{grade}") for grade in ("10", 7, 1, "KG2")))
        self.assertEqual([item["grade"] for item in self.choices()["sections"]], ["KG2", "1", "7", "10"])

    def test_a_week_has_every_topic_with_the_newest_day_first(self):
        self.store_a_week()
        self.store(self.ids["Math", "7"], "Seventh grade", at(2, 9))
        homework = ["Thursday too", "Thursday", "Tuesday evening", "Tuesday", "Sunday", "Saturday"]
        first_week = {"lessons": ["Fractions"], "homework": homework, "exams": ["Late exam", "Early exam"],
                      "announcements": ["Trip"]}
        self.assertEqual(self.titles(FIRST_WEEK, now=at(9, 11)), first_week)
        self.assertEqual(self.titles(SECOND_WEEK),
                         {"homework": ["Friday", "Next Sunday"], "announcements": ["Fair", "Sale"]})
        self.assertEqual(self.titles("2027-02-21"), {"homework": ["The week before"]})
        self.assertEqual(self.titles("2027-02-14"), {})
        self.assertEqual(self.titles(FIRST_WEEK, section=self.seventh), {"homework": ["Seventh grade"]})

        found = self.week(FIRST_WEEK)
        self.assertEqual((found["week"], len(found["homework"])), ({"first": FIRST_WEEK, "last": "2027-03-04"}, 6))
        self.assertEqual(found["homework"][2], {
            "subjects": ["Math"], "title": "Tuesday evening",
            "source_link": "https://classroom.google.com/Tuesday evening",
            "published_on": "2027-03-02", "summary_date": "2027-03-03"})

    def test_the_posts_of_days_off_wait_for_the_next_school_day(self):
        self.store_a_week()
        # Until 09:00 on Sunday, the week that just ended is still the latest one.
        for now in (at(5, 11), at(6, 11), at(7, 8)):
            with self.subTest(now=now):
                self.assertEqual(self.choices(now)["weeks"][0]["first"], FIRST_WEEK)
                found = self.titles(FIRST_WEEK)
                self.assertEqual((found["homework"][:2], found["announcements"]),
                                 (["Friday", "Thursday too"], ["Sale", "Trip"]))
        self.assertEqual(self.choices(at(7, 11))["weeks"][0]["first"], SECOND_WEEK)
        self.assertEqual(self.titles(SECOND_WEEK),
                         {"homework": ["Friday", "Next Sunday"], "announcements": ["Fair", "Sale"]})
        found = self.titles(FIRST_WEEK)
        self.assertEqual((found["homework"][:1], found["announcements"]), (["Thursday too"], ["Trip"]))

        # A holiday that is added later moves the posts, and a week without school disappears.
        for day in range(7, 12):
            self.lists.add_holiday("Fake feast", at(day, 0).date(), at(day, 0).date())
        self.assertEqual([item["first"] for item in self.choices(at(15, 11))["weeks"]][:2], ["2027-03-14", FIRST_WEEK])
        self.assertEqual(self.titles("2027-03-14")["homework"], ["Friday", "Next Sunday"])
        self.assertEqual(self.request(SECOND_WEEK).status_code, 404)

    def test_the_latest_week_is_what_families_see(self):
        self.store_a_week()
        self.store(self.science, "Trip", at(3, 11), "announcements", "announcement", "2")
        self.store(self.math, "Trip", at(3, 12), "announcements", "announcement", "3")
        self.lists.add_holiday("Fake day", at(3, 0).date(), at(3, 0).date())
        for day, hour in ((2, 11), (2, 20), (3, 11), (4, 11), (4, 23), (5, 11), (6, 11), (7, 8), (8, 11), (9, 11)):
            with self.subTest(day=day, hour=hour):
                week = self.week(self.choices(at(day, hour))["weeks"][0]["first"])
                for topic in ("lessons", "homework"):
                    answer = self.as_parent("GET", f"/children/{self.maya}/{topic}?period=week").json()
                    self.assertEqual(week[topic], answer["assignments"])
                    for key in ("week", "exams", "announcements", "unverified_subjects"):
                        self.assertEqual(week[key], answer[key], key)

    def test_every_post_is_in_one_week(self):
        times = {number: at(1, 1) + timedelta(hours=7 * number) for number in range(-20, 40)}
        with self.sessions.begin() as session:
            session.add_all(
                ClassPost(class_invite_id=self.math, kind="coursework", post_id=str(number), topic="homework",
                          title=str(number), published_at=published_at)
                for number, published_at in times.items()
            )
        for days_off in ((), (4,), (7,), (7, 8, 9, 10, 11), (1, 2, 3, 4, 9)):
            for day in days_off:
                self.lists.add_holiday("Fake day", at(day, 0).date(), at(day, 0).date())
            for now in (at(4, 23), at(6, 11), at(9, 12), at(12, 8), at(14, 9)):
                with self.subTest(days_off=days_off, now=now):
                    shown = [int(title) for week in self.choices(now)["weeks"]
                             for title in self.titles(week["first"]).get("homework", [])]
                    _, _, end = summary_window(now, {at(day, 0).date() for day in days_off})
                    self.assertEqual(sorted(shown),
                                     [number for number, time in times.items() if time <= now and time < end])
            for item in self.client.get("/admin/term").json()["holidays"]:
                self.post(f"/holidays/{item['holiday_id']}/remove")

    def test_a_subject_that_was_not_read_after_the_week_is_named(self):
        self.read(at(9, 8, 31))
        for read_at, first_week, second_week in (
            (at(9, 8, 31), [], []), (at(9, 8, 29), [], ["Math"]), (at(5, 0), [], ["Math"]),
            (at(4, 23), ["Math"], ["Math"]), (None, ["Math"], ["Math"]),
        ):
            with self.subTest(read_at=read_at):
                self.read(read_at, self.math)
                self.assertEqual(self.week(FIRST_WEEK, now=at(9, 11))["unverified_subjects"], first_week)
                self.assertEqual(self.week(SECOND_WEEK)["unverified_subjects"], second_week)

    def test_only_a_choice_of_the_running_term_is_shown(self):
        self.store(self.math, "Old term", at(2, 9))
        self.now = at(9, 11)
        self.assertEqual(self.titles(FIRST_WEEK), {"homework": ["Old term"]})
        with self.sessions() as session:
            first_grade = session.scalar(select(Section.id).where(Section.grade == "1"))
        for first, section, status in (
            ("2027-03-01", None, 404), ("2027-03-14", None, 404), ("2027-01-24", None, 404), ("0001-01-01", None, 404),
            (FIRST_WEEK, first_grade, 404), (FIRST_WEEK, 2**31 - 1, 404), (FIRST_WEEK, 2**31, 422),
            (FIRST_WEEK, "x", 422), ("latest", None, 422),
        ):
            with self.subTest(first=first, section=section):
                self.assertEqual(self.request(first, section).status_code, status)

        # The term has ended, and then a new one starts without classes.
        self.lists.set_term("Fake term", date(2027, 1, 31), date(2027, 3, 8))
        self.assertEqual(self.choices(), {"sections": [], "weeks": []})
        self.assertEqual(self.request(FIRST_WEEK).status_code, 404)
        self.lists.set_term("Next term", date(2027, 3, 1), date(2027, 6, 1))
        self.load(STUDENTS)
        found = self.choices()
        self.assertEqual(found["sections"], [])
        self.assertEqual([item["first"] for item in found["weeks"]], [SECOND_WEEK, FIRST_WEEK])
        self.assertEqual(self.request(FIRST_WEEK).status_code, 404)

    def test_opening_the_archive_changes_nothing(self):
        self.store_a_week()

        def records():
            with self.sessions() as session:
                return [session.scalar(select(func.count()).select_from(model)) for model in (AuditEvent, ClassPost)]

        before = records()
        self.week(FIRST_WEEK, now=at(9, 11))
        self.assertEqual(records(), before)
