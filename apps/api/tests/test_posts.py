import unittest
from datetime import date, datetime, timedelta

from sqlalchemy import update

from app.homework import AMMAN
from app.models import ClassInvite, ClassPost, SyncRun, UserSession
from app.posts import last_due_read, term_holidays
from app.sync import run_sync
from test_classes import row
from test_families import LINA, MAYA, OMAR, STUDENTS
from test_names import arabic
from test_sync import PostCase, post

MONDAY = datetime(2027, 3, 1, 12, tzinfo=AMMAN)


def at(day, hour, minute=0):
    """A time in the first week of March 2027. Monday is day 1, and Sunday is day 7."""
    return MONDAY.replace(day=day, hour=hour, minute=minute)


class DueReadTests(unittest.TestCase):
    def test_the_latest_scheduled_read_that_should_be_finished(self):
        for now, due in (
            (at(1, 8, 59), at(1, 18, 5) - timedelta(days=1)), (at(1, 9), at(1, 8, 30)), (at(1, 14, 59), at(1, 8, 30)),
            (at(1, 15), at(1, 14, 30)), (at(1, 18, 34), at(1, 14, 30)), (at(1, 18, 35), at(1, 18, 5)),
            (at(2, 0, 5), at(1, 18, 5)), (at(5, 20), at(5, 18, 5)), (at(6, 12), at(6, 8, 30)),
            (at(7, 8, 59), at(6, 18, 5)),
        ):
            with self.subTest(now=now):
                self.assertEqual(last_due_read(now), due)


class StoredPostCase(PostCase):
    """The section of Maya (5 B) has mathematics and science. Lina's section has no classes."""

    def setUp(self):
        super().setUp()
        family = self.families.create(3)
        for name in (MAYA, OMAR, LINA):
            self.submit(family.token, 1, name)
        self.maya, self.omar, self.lina = (str(student.id) for student in self.families.children_of(1))
        self.ids = {(item["subject"], item["grade"]): item["class_id"]
                    for item in self.client.get("/admin/classes").json()}
        self.math, self.science = self.ids["Math", "5"], self.ids["Science", "5"]
        with self.sessions.begin() as session:
            # These tests move the clock by days, and an administrator's session lasts 12 hours.
            session.execute(update(UserSession).values(expires_at=self.now + timedelta(days=30)))

    def read(self, time, *class_ids):
        with self.sessions.begin() as session:
            session.execute(update(ClassInvite).where(ClassInvite.id.in_(class_ids or self.ids.values()))
                            .values(read_at=time))

    def store(self, class_id, title, published_at, topic="homework", kind="coursework", post_id=None):
        with self.sessions.begin() as session:
            session.add(ClassPost(class_invite_id=class_id, kind=kind, post_id=post_id or title, topic=topic, title=title,
                                  link=f"https://classroom.google.com/{post_id or title}", published_at=published_at))

    def store_a_week(self):
        """Posts from the days around the week that ends on Thursday 4 March."""
        before = at(1, 0) - timedelta(days=4)  # Thursday.
        for class_id, title, published_at, topic in (
            (self.math, "The week before", before.replace(hour=23), "homework"),
            (self.science, "Saturday", (before + timedelta(days=2)).replace(hour=12), "homework"),
            (self.math, "Sunday", (before + timedelta(days=3)).replace(hour=10), "homework"),
            (self.math, "Tuesday", at(2, 10), "homework"), (self.math, "Tuesday evening", at(2, 19), "homework"),
            (self.science, "Thursday", at(4, 9), "homework"), (self.math, "Thursday too", at(4, 10), "homework"),
            (self.math, "Friday", at(5, 10), "homework"), (self.math, "Next Sunday", at(7, 10), "homework"),
            (self.math, "Fractions", at(3, 10), "lessons"),
            (self.math, "Early exam", at(1, 10), "exams"), (self.science, "Late exam", at(2, 20), "exams"),
            (self.math, "Trip", at(3, 10), "announcements"), (self.math, "Sale", at(5, 9), "announcements"),
            (self.science, "Fair", at(7, 10), "announcements"),
        ):
            self.store(class_id, title, published_at, topic)


class StoredAnswerTests(StoredPostCase):
    def ask(self, topic="homework", child=None, now=None, period=""):
        self.now = now or self.now
        reply = self.as_parent("GET", f"/children/{child or self.maya}/{topic}{period}")
        self.assertEqual((reply.status_code, reply.headers["cache-control"]), (200, "no-store"), reply.text)
        return reply.json()

    def titles(self, **values):
        return [item["title"] for item in self.ask(**values)["assignments"]]

    def test_an_answer_lists_the_section_posts_by_subject(self):
        self.store(self.science, "Plants", at(1, 9))
        self.store(self.math, "Second", at(1, 10))
        self.store(self.math, "First", at(1, 18) - timedelta(days=1))
        self.store(self.math, "Fractions", at(1, 9), topic="lessons")
        self.store(self.ids["Math", "7"], "Seventh grade", at(1, 9))
        self.read(at(1, 8, 31))
        self.read(at(1, 8, 33), self.math)
        answer = self.ask()
        self.assertEqual([answer[key] for key in ("status", "summary_date", "unverified_subjects", "week", "holiday")],
                         ["found", "2027-03-01", [], None, None])
        self.assertEqual(datetime.fromisoformat(answer["updated_at"]), at(1, 8, 31))
        self.assertEqual(answer["assignments"], [
            {"subjects": ["Math"], "title": "First", "source_link": "https://classroom.google.com/First",
             "published_on": "2027-02-28", "summary_date": "2027-03-01"},
            {"subjects": ["Math"], "title": "Second", "source_link": "https://classroom.google.com/Second",
             "published_on": "2027-03-01", "summary_date": "2027-03-01"},
            {"subjects": ["Science"], "title": "Plants", "source_link": "https://classroom.google.com/Plants",
             "published_on": "2027-03-01", "summary_date": "2027-03-01"},
        ])
        self.assertEqual(self.titles(topic="lessons"), ["Fractions"])
        self.assertEqual(self.titles(child=self.omar), ["Seventh grade"])

    def test_every_answer_lists_the_announcements_apart_from_its_own_topic(self):
        for class_id, title, topic in (
            (self.science, "Science exam", "exams"), (self.math, "Math exam", "exams"),
            (self.math, "Sports course", "announcements"), (self.math, "Exercises", "homework"),
            (self.ids["Math", "7"], "Another section", "exams"),
        ):
            self.store(class_id, title, at(1, 9), topic)
        self.store(self.math, "Earlier exam", at(1, 9) - timedelta(days=2), "exams")
        for read_at, statuses in ((at(1, 8, 31), ("found", "empty")), (None, ("found", "unverified"))):
            self.read(read_at)
            for topic, status, titles in zip(("homework", "lessons"), statuses, (["Exercises"], []), strict=True):
                with self.subTest(read_at=read_at, topic=topic):
                    answer = self.ask(topic)
                    self.assertEqual((answer["status"], [item["title"] for item in answer["assignments"]]),
                                     (status, titles))
                    self.assertEqual(answer["exams"], [
                        {"subjects": [subject], "title": title, "source_link": f"https://classroom.google.com/{title}",
                         "published_on": "2027-03-01", "summary_date": "2027-03-01"}
                        for subject, title in (("Math", "Math exam"), ("Science", "Science exam"))])
                    self.assertEqual([item["title"] for item in answer["announcements"]], ["Sports course"])

    def test_an_announcement_in_several_classes_is_listed_once_with_its_subjects(self):
        evening_before = at(1, 19) - timedelta(days=1)
        for number, (class_id, title, published_at, topic, kind) in enumerate((
            (self.math, "Trip", at(1, 9), "announcements", "announcement"),
            (self.science, "Trip", at(1, 9, 30), "announcements", "announcement"),
            (self.math, "Trip", at(1, 10), "announcements", "announcement"),  # Published twice by mistake.
            (self.science, "Trip", evening_before, "announcements", "announcement"),
            (self.math, "Trip on Monday", at(1, 11), "announcements", "announcement"),
            (self.math, None, at(1, 12), "announcements", "announcement"),  # Without words, two posts can differ.
            (self.science, None, at(1, 12), "announcements", "announcement"),
            (self.math, "Exam", at(1, 9), "exams", "announcement"),
            (self.science, "Exam", at(1, 9), "exams", "announcement"),
            (self.math, "Page 5", at(1, 9), "homework", "announcement"),
            (self.science, "Page 5", at(1, 9), "homework", "announcement"),
            (self.math, "Exercises", at(1, 9), "homework", "coursework"),
            (self.science, "Exercises", at(1, 9), "homework", "coursework"),
        )):
            self.store(class_id, title, published_at, topic, kind, str(number))
        math, science, both, today = ["Math"], ["Science"], ["Math", "Science"], "2027-03-01"
        answer = self.ask(now=at(1, 13))
        self.assertEqual({part: [
            (item["title"], item["subjects"], item["published_on"], item["source_link"].rsplit("/", 1)[1])
            for item in answer[part]
        ] for part in ("assignments", "exams", "announcements")}, {
            "assignments": [("Page 5", both, today, "9"), ("Exercises", math, today, "11"),
                            ("Exercises", science, today, "12")],
            "exams": [("Exam", both, today, "7")],
            "announcements": [
                ("Trip", both, today, "0"), ("Trip on Monday", math, today, "4"), (None, math, today, "5"),
                ("Trip", science, "2027-02-28", "3"), (None, science, today, "6"),
            ],
        })

    def test_a_class_for_every_subject_does_not_name_one(self):
        for name in (f"{arabic('jmye')} {arabic('almwad')}", "All Subjects", "Everything"):
            with self.subTest(name=ascii(name)):
                self.save(row(5, "B", name, "fakeal1"))
                class_id = next(item["class_id"] for item in self.client.get("/admin/classes").json()
                                if item["subject"] == name)
                self.store(class_id, "First letter", at(1, 9), "lessons")
                self.read(at(1, 8, 31), class_id)
                answer = self.ask("lessons")
                self.assertEqual([(item["subjects"], item["title"]) for item in answer["assignments"]],
                                 [(["Everything"] if name == "Everything" else [], "First letter")])
                self.read(None, class_id)
                self.assertEqual(self.ask("lessons")["unverified_subjects"], [name])

    def test_the_summary_period_decides_which_posts_appear(self):
        start = at(1, 18) - timedelta(days=1)
        for title, published in (("Too early", start - timedelta(minutes=1)), ("Start", start),
                                 ("Later today", at(1, 13)), ("End", at(1, 18)), ("Thursday", at(4, 23, 59))):
            self.store(self.math, title, published)
        for now, expected in (
            (at(1, 12), ["Start"]), (at(1, 13), ["Start", "Later today"]), (at(1, 23), ["Start", "Later today"]),
            (at(2, 8, 59), ["Start", "Later today"]), (at(2, 9), ["End"]), (at(5, 8, 59), ["Thursday"]),
            (at(5, 9), ["Thursday", "End", "Start", "Later today", "Too early"]),
        ):
            with self.subTest(now=now):
                self.assertEqual(self.titles(now=now), expected)

    def test_the_first_school_day_includes_the_days_off_before_it(self):
        for title, published in (("Wednesday", at(3, 20)), ("Thursday", at(4, 20)), ("Friday", at(5, 10)),
                                 ("Sunday", at(7, 10)), ("Monday", at(8, 10))):
            self.store(self.math, title, published)
        thursday, sunday = date(2027, 3, 4), date(2027, 3, 7)
        for holiday, expected in (
            (None, {4: ["Wednesday", "Thursday"], 7: ["Friday", "Sunday"], 8: ["Monday"]}),
            (sunday, {4: ["Wednesday", "Thursday"], 8: ["Friday", "Sunday", "Monday"]}),
            (thursday, {3: ["Wednesday"], 8: ["Thursday", "Friday", "Sunday", "Monday"]}),
        ):
            if holiday:
                self.lists.add_holiday("Fake day", holiday, holiday)
            for day, titles in expected.items():
                with self.subTest(holiday=holiday, day=day):
                    answer = self.ask(now=at(day, 22))
                    self.assertEqual((answer["summary_date"], [item["title"] for item in answer["assignments"]]),
                                     (f"2027-03-0{day}", titles))

    def week(self, day, period="", part="assignments", **values):
        """The posts of an answer at 11:00, as [day of the summary, title], and with the day of publication if it differs."""
        answer = self.ask(now=at(day, 11), period=period, **values)
        return answer, [[*dict.fromkeys(int(item[key][-2:]) for key in ("summary_date", "published_on")), item["title"]]
                        for item in answer[part]]

    def test_a_day_without_school_shows_the_week_with_the_newest_posts_first(self):
        self.store_a_week()
        until_thursday = [[4, "Thursday too"], [4, "Thursday"], [3, 2, "Tuesday evening"], [2, "Tuesday"],
                          [28, "Sunday"], [28, 27, "Saturday"]]
        # The posts of a day off are new, also on a holiday, whose name is shown only on its own days.
        for added, day, last, posts, holiday in (
            (None, 5, 4, [[5, "Friday"], *until_thursday], None), (None, 6, 4, [[5, "Friday"], *until_thursday], None),
            ("Fake feast", 4, 3, until_thursday, "Fake feast"), (None, 5, 3, [[5, "Friday"], *until_thursday], None),
            ("Fake trip", 5, 3, [[5, "Friday"], *until_thursday], "Fake trip"),
        ):
            if added:
                self.lists.add_holiday(added, at(day, 0).date(), at(day, 0).date())
            with self.subTest(added=added, day=day):
                answer, found = self.week(day)
                self.assertEqual(found, posts)
                self.assertEqual([answer[key] for key in ("status", "summary_date", "week", "holiday")], [
                    "found", f"2027-03-0{day}", {"first": "2027-02-28", "last": f"2027-03-0{last}"}, holiday])
        self.assertEqual(self.week(6, topic="lessons")[1], [[3, "Fractions"]])
        for part, titles in (("exams", ["Late exam", "Early exam"]), ("announcements", ["Sale", "Trip"])):
            self.assertEqual([item[-1] for item in self.week(6, part=part)[1]], titles)
        # The next school day has only its own summary again.
        self.assertEqual(self.week(7)[1], [[7, 4, "Thursday too"], [7, 5, "Friday"], [7, "Next Sunday"], [7, 4, "Thursday"]])

    def test_a_school_day_shows_the_week_only_when_it_is_asked_for(self):
        self.store_a_week()
        this_week = [[3, 2, "Tuesday evening"], [2, "Tuesday"], [28, "Sunday"], [28, 27, "Saturday"]]
        last_week = [[4, "Thursday too"], [4, "Thursday"], *this_week]
        for day, first, posts, own in (
            (3, "02-28", this_week, [[3, 2, "Tuesday evening"]]),
            # The first school day shows the week before it, and then a new week starts.
            (7, "02-28", [[7, 5, "Friday"], [7, "Next Sunday"], *last_week], [[7, 5, "Friday"], [7, "Next Sunday"]]),
            (8, "03-07", [[7, 5, "Friday"], [7, "Next Sunday"]], []),
        ):
            with self.subTest(day=day):
                answer, found = self.week(day, "?period=week")
                self.assertEqual((found, answer["week"], answer["summary_date"], answer["holiday"]), (
                    posts, {"first": f"2027-{first}", "last": f"2027-03-0{day}"}, f"2027-03-0{day}", None))
                answer, found = self.week(day)
                self.assertEqual((found, answer["week"]), (own, None))

    def test_a_week_says_which_subjects_were_not_read(self):
        for day, period in ((3, "?period=week"), (5, "")):
            for math, science, status in ((at(day, 8, 31), at(day, 8, 31), "empty"), (at(day, 8, 31), at(1, 9), "partial"),
                                          (at(1, 9), at(1, 9), "unverified")):
                with self.subTest(day=day, status=status):
                    self.read(math, self.math)
                    self.read(science, self.science)
                    answer, _ = self.week(day, period)
                    self.assertEqual((answer["status"], answer["week"]["first"]), (status, "2027-02-28"))
        self.assertEqual(self.week(3, "?period=week", child=self.lina)[0]["status"], "no_classes")

    def test_a_request_for_a_week_has_the_same_protection(self):
        for user, child, period, status in ((1, self.maya, "week", 200), (1, self.maya, "month", 422),
                                            (9, self.maya, "week", 404), ("none", self.maya, "week", 401)):
            with self.subTest(user=user, period=period):
                reply = self.as_parent("GET", f"/children/{child}/homework?period={period}", user=user)
                self.assertEqual((reply.status_code, reply.headers["cache-control"]), (status, "no-store"))

    def test_only_holidays_of_the_current_term_count(self):
        def days():
            with self.sessions() as session:
                return {day.day: name for day, name in term_holidays(session).items()}

        self.assertEqual(days(), {})
        self.lists.add_holiday("Fake day", date(2027, 3, 11), date(2027, 3, 11))
        self.lists.add_holiday("Fake feast", date(2027, 3, 9), date(2027, 3, 11))
        # The name of the one that started last is shown.
        self.assertEqual(days(), {9: "Fake feast", 10: "Fake feast", 11: "Fake day"})
        self.lists.set_term("Next term", date(2027, 3, 1), date(2027, 6, 1))
        self.assertEqual(days(), {})

    def test_an_unread_subject_is_never_reported_as_empty(self):
        recent, old = at(1, 8, 31), at(1, 8, 29)
        for math, science, status, unverified, updated in (
            (recent, recent, "empty", [], recent), (recent, old, "partial", ["Science"], recent),
            (None, recent, "partial", ["Math"], recent), (old, old, "unverified", ["Math", "Science"], None),
            (None, None, "unverified", ["Math", "Science"], None),
        ):
            with self.subTest(math=math, science=science):
                self.read(math, self.math)
                self.read(science, self.science)
                for topic in ("homework", "lessons"):
                    answer = self.ask(topic)
                    self.assertEqual((answer["status"], answer["unverified_subjects"]), (status, unverified))
                    self.assertEqual(
                        answer["updated_at"] and datetime.fromisoformat(answer["updated_at"]), updated)
        self.store(self.math, "Known", at(1, 7))
        answer = self.ask()
        self.assertEqual((answer["status"], answer["unverified_subjects"], len(answer["assignments"])),
                         ("found", ["Math", "Science"], 1))
        self.assertEqual(self.ask(child=self.lina)["status"], "no_classes")

    def test_every_day_needs_its_own_reads(self):
        for read_at, now, status in (
            (at(1, 14, 31), at(1, 18, 34), "empty"), (at(1, 14, 31), at(1, 18, 35), "unverified"),
            (at(5, 8, 31), at(5, 12), "empty"), (at(5, 8, 31), at(6, 12), "unverified"),  # Friday and Saturday.
            (at(6, 18, 6), at(7, 8, 59), "empty"), (at(6, 18, 6), at(7, 9), "unverified"),
        ):
            with self.subTest(read_at=read_at, now=now):
                self.read(read_at)
                self.assertEqual(self.ask(now=now)["status"], status)

    def test_classes_of_an_earlier_term_are_not_read_or_shown(self):
        self.store(self.math, "Old term", at(1, 9))
        self.read(self.now)
        self.assertEqual(self.titles(), ["Old term"])
        self.lists.set_term("Next term", at(1, 0).date(), at(1, 0).date() + timedelta(days=60))
        self.load(STUDENTS)
        self.families.carry_over()
        maya = next(str(student.id) for student in self.families.children_of(1)
                    if self.cipher.decrypt(student.encrypted_name).value == MAYA)
        self.assertEqual(self.ask(child=maya)["status"], "no_classes")
        self.assertEqual(self.syncer().linked_classes(), {})

    def test_answers_follow_the_family_and_the_term(self):
        self.store(self.math, "Exercises", at(1, 9))
        for user, path, status in ((9, f"/children/{self.maya}/homework", 404), (1, "/children/999/homework", 404),
                                   ("none", f"/children/{self.maya}/homework", 401)):
            self.assertEqual(self.as_parent("GET", path, user=user).status_code, status)
        self.lists.set_term("Fake term", at(1, 0).date() - timedelta(days=60), at(1, 0).date() - timedelta(days=1))
        self.assertEqual(self.as_parent("GET", f"/children/{self.maya}/homework").status_code, 404)

    def test_the_administrator_sees_the_last_read_and_classes_that_missed_it(self):
        def outdated():
            return [item["outdated"] for item in self.client.get("/admin/classes").json()]

        self.assertIsNone(self.client.get("/admin/last-read").json())
        self.assertEqual(outdated(), [True, True, True])
        self.publish("c-math", coursework=[post("1", title="Secret title")])
        self.google.courses["token-1"].pop(1)
        with open("/dev/null", "w") as output:
            self.assertEqual(run_sync(self.syncer(), [1, 2], output), 3)
        reply = self.client.get("/admin/last-read")
        self.assertEqual({key: value for key, value in reply.json().items() if key != "finished_at"},
                         {"status": "partial", "failed_accounts": [], "unlinked_courses": 1})
        self.assertEqual(reply.headers["cache-control"], "no-store")
        self.assertEqual(outdated(), [False, True, False])
        self.assertEqual(self.titles(), ["Secret title"])
        self.now += timedelta(hours=3)
        self.assertEqual(outdated(), [True, True, True])

        with self.sessions.begin() as session:
            session.add(SyncRun(kind="measurement", status="succeeded", finished_at=self.now))
            session.add(SyncRun(kind="posts", status="running"))
        self.assertEqual(self.client.get("/admin/last-read").json()["status"], "partial")
        with self.sessions.begin() as session:
            session.add(SyncRun(kind="posts", status="failed", finished_at=self.now))
        self.assertEqual({key: value for key, value in self.client.get("/admin/last-read").json().items()
                          if key != "finished_at"}, {"status": "failed", "failed_accounts": [], "unlinked_courses": 0})
