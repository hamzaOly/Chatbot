import io
import itertools
import os
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import httpx
from sqlalchemy import select

from app.classes import course_key
from app.models import ClassInvite, ClassPost, SyncRun
from app.sync import COURSE_FIELDS, POST_FIELDS, PostSync, SyncError, main, run_sync, short_title, topic_of
from test_classes import ClassCase, link, row
from test_names import arabic
from test_sync_measure import RESULT_KEYS, FakeClassroom, tokens

MATH, SCIENCE = row(5, "B", "Math", "fakema1"), row(5, "B", "Science", "fakesc1")
SEVENTH = row(7, "A", "Math", "fakema7")
HOMEWORK, EXAM = arabic("wajb"), arabic("amtHan")


def course(course_id, code, state="ACTIVE"):
    """A course as Google lists it. Its link has no class code."""
    return {"id": course_id, "courseState": state, "name": "Secret course name",
            "alternateLink": link(code).partition("?")[0]}


def post(post_id, course_id="c-math", created="2027-03-01T07:00:00Z", **values):
    return {"id": post_id, "courseId": course_id, "state": "PUBLISHED", "creationTime": created,
            "alternateLink": f"https://classroom.google.com/c/x/a/{post_id}/details", **values}


class PostCase(ClassCase):
    """Three linked classes and one course without a link, read from simulated Google replies."""

    def setUp(self):
        super().setUp()
        self.save(MATH, SCIENCE, SEVENTH)
        self.google = FakeClassroom()
        self.google.courses = {"token-1": [
            course("c-math", "fakema1"), course("c-science", "fakesc1"), course("c-seventh", "fakema7"),
            course("c-other", "fakeot1"), course("c-old", "fakeol1", state="ARCHIVED"),
        ]}
        self.google.taught = {"token-1": ["c-math", "c-science", "c-seventh", "c-other"]}

    def publish(self, course_id, *, announcements=(), coursework=(), materials=()):
        for collection, items in (("announcements", announcements), ("courseWork", coursework),
                                  ("courseWorkMaterials", materials)):
            self.google.posts[course_id, collection] = [list(items)]

    def syncer(self, access_token=None):
        return PostSync(
            access_token or tokens(), self.sessions, self.cipher, httpx.MockTransport(self.google),
            sleep=lambda seconds: None, clock=itertools.count().__next__, now=lambda: self.now,
        )

    def sync(self, *numbers, access_token=None):
        return self.syncer(access_token).run(numbers or [1])

    def stored(self, subject="Math", section="5"):
        """The class's posts as kind and ID to topic, title, and publication time."""
        with self.sessions() as session:
            wanted = [item["class_id"] for item in self.client.get("/admin/classes").json()
                      if (item["subject"], item["grade"]) == (subject, section)]
            return {
                (item.kind, item.post_id): (item.topic, item.title, item.published_at)
                for item in session.scalars(select(ClassPost).where(ClassPost.class_invite_id.in_(wanted)))
            }

    def read_times(self):
        with self.sessions() as session:
            return dict(session.execute(select(ClassInvite.subject_key, ClassInvite.read_at)
                                        .order_by(ClassInvite.position.desc())).all())


class SyncTests(PostCase):
    def test_stores_the_posts_of_linked_classes_and_never_reads_the_others(self):
        self.publish("c-math", announcements=[post("1", text="Today we studied\n fractions")],
                     coursework=[post("1", title="Exercises 1 to 4", description="Secret description")],
                     materials=[post("2", title="Worksheet")])
        self.publish("c-seventh", coursework=[post("9", "c-seventh", title="Seventh grade only")])
        self.publish("c-other", coursework=[post("5", "c-other", title="Not linked")])

        status, counts = self.sync()

        self.assertEqual(status, "succeeded")
        created = datetime(2027, 3, 1, 7, tzinfo=UTC)
        self.assertEqual(self.stored(), {
            ("announcement", "1"): ("announcements", "Today we studied fractions", created),
            ("coursework", "1"): ("homework", "Exercises 1 to 4", created),
            ("material", "2"): ("lessons", "Worksheet", created),
        })
        self.assertEqual(self.stored("Science"), {})
        self.assertEqual([title for _, title, _ in self.stored("Math", "7").values()], ["Seventh grade only"])
        self.assertEqual(set(self.read_times().values()), {self.now})
        self.assertEqual(counts["classes"], {"read": 3, "unread": 0, "unread_by_reason": {}})
        self.assertEqual(counts["courses"], {"unlinked": 1})
        self.assertEqual(counts["posts"], {
            "homework": 2, "lessons": 1, "exams": 0, "announcements": 1,
            "for_chosen_students": 0, "attendance_lists": 0})

        # The archived course and the one without a class link are listed, but their posts are not requested.
        self.assertEqual({path.split("/")[1] for _, path, _ in self.google.requests if "/" in path},
                         {"c-math", "c-science", "c-seventh"})
        for _, path, params in self.google.requests:
            if path == "courses" and "teacherId" not in params:
                self.assertEqual(params["fields"], COURSE_FIELDS)
            elif "/" in path:
                kind = path.split("/")[2]
                body = "text" if kind == "announcements" else "title"
                self.assertEqual(params["fields"], f"nextPageToken,{RESULT_KEYS[kind]}({POST_FIELDS},{body})")
                self.assertEqual([value for key, value in params.multi_items() if key.endswith("States")], ["PUBLISHED"])

    def test_only_posts_for_the_whole_class_with_classroom_links_are_kept(self):
        self.publish("c-math", coursework=[
            post("1", title="Everyone", assigneeMode="ALL_STUDENTS"),
            post("2", title="One student", assigneeMode="INDIVIDUAL_STUDENTS"),
            post("3", title="New mode", assigneeMode="SOMETHING_NEW"),
            {**post("4", title="Draft"), "state": "DRAFT"},
            post("5", title="Odd link", alternateLink="https://evil.test/"),
        ], announcements=[post("6")])
        _, counts = self.sync()
        with self.sessions() as session:
            stored = {item.post_id: (item.title, item.link) for item in session.scalars(select(ClassPost))}
        self.assertEqual(stored, {
            "1": ("Everyone", "https://classroom.google.com/c/x/a/1/details"), "5": ("Odd link", None),
            "6": (None, "https://classroom.google.com/c/x/a/6/details"),
        })
        self.assertEqual(counts["posts"]["for_chosen_students"], 2)

    def test_attendance_lists_are_not_stored(self):
        absence, absentees = arabic("algyab"), arabic("alga\N{ARABIC LETTER YEH WITH HAMZA ABOVE}bwn")
        names, reason = arabic("Asma'"), arabic("sbb")
        lists = [f"{absence} Maya Omar", f"\n* 5/10 {arabic('gyab')}: Maya", f"{absentees}: Maya",
                 f"{absence} {EXAM} Maya", "Absent today: Maya", f"5/10 {names} pupils {absentees}: Maya",
                 f"Please send the {reason} {arabic('gyab')} Maya", f"one two three four five {reason} {absence} Maya"]
        others = [f"{arabic('bsbb')} {absence} Maya", "Maya was absent", HOMEWORK, f"{names} winners: Maya",
                  f"one two three four five six {reason} {absence} Maya", f"{EXAM}: {reason} for {absence}"]
        self.publish("c-math", announcements=[
            post(str(number), text=text) for number, text in enumerate([*lists, *others])
        ], coursework=[post("title", title=absence)])
        output = io.StringIO()
        self.assertEqual(run_sync(self.syncer(), [1], output), 0)
        self.assertCountEqual([title for _, title, _ in self.stored().values()], [*others, absence])
        self.assertIn(f"questions about absences, not stored: {len(lists)}\n", output.getvalue())
        self.assertNotIn("Maya", output.getvalue())

    def test_the_kind_and_the_words_of_a_post_decide_its_topic(self):
        for kind, text, topic in (
            ("coursework", "Anything", "homework"), ("coursework", EXAM, "homework"),
            ("material", "Worksheet", "lessons"), ("material", EXAM, "lessons"),
            ("material", f"{HOMEWORK} {EXAM}", "homework"), ("material", "Homework 3", "homework"),
            ("material", arabic("wAjb"), "lessons"),
            ("material", f"{arabic('Hl')} {arabic('al')}{HOMEWORK}", "lessons"),
            ("material", f"{arabic('alHlwl')}: {HOMEWORK} 3", "lessons"), ("material", "Homework answers", "lessons"),
            ("material", f"{HOMEWORK} {arabic('almrHlT')} 2", "homework"),  # "Stage" contains the word for solution.
            ("announcement", f"{arabic('Hl')} {arabic('al')}{HOMEWORK}", "homework"),
            ("announcement", "Today we studied fractions", "announcements"), ("announcement", "", "announcements"),
            ("announcement", f"al{HOMEWORK}: 5", "homework"), ("announcement", f"{arabic('al')}{HOMEWORK}at", "homework"),
            ("announcement", "HOMEWORK: page 5", "homework"),
            ("announcement", arabic("waj\N{ARABIC KASRA}b"), "homework"),
            ("announcement", arabic("wa\N{ARABIC TATWEEL}jb"), "homework"),
            ("announcement", arabic("wAjb"), "announcements"),  # "And answer" differs only by its hamza.
            ("announcement", arabic("w ajb"), "announcements"),
            ("announcement", f"{arabic('al')}{EXAM}{arabic('at')} 5", "exams"),
            ("announcement", arabic("aKtbar"), "exams"), ("announcement", arabic("kwyz"), "exams"),
            ("announcement", arabic("ImtHan"), "exams"),  # A common spelling with a hamza that does not belong there.
            ("announcement", arabic("alIKtbar"), "exams"), ("announcement", arabic("am\N{ARABIC TATWEEL}tHan"), "exams"),
            ("announcement", "EXAM tomorrow", "exams"), ("announcement", "Quiz2 and the unit tests", "exams"),
            ("announcement", f"{arabic('al')}quiz", "exams"),
            ("announcement", "For example, the latest contest on Quizlet", "announcements"),
            ("announcement", f"{EXAM} {HOMEWORK}", "homework"),
        ):
            with self.subTest(kind=kind, text=ascii(text)):
                self.assertEqual(topic_of(kind, text), topic)

    def test_long_titles_are_cut_to_one_line(self):
        self.assertEqual(short_title(" one\n\n two\t\0 "), "one two")
        self.assertIsNone(short_title(" \n "))
        self.assertEqual(short_title("a" * 200), "a" * 200)
        self.assertEqual(short_title("a" * 500), "a" * 199 + "\N{HORIZONTAL ELLIPSIS}")
        self.publish("c-math", announcements=[
            post("1", text="a" * 300 + HOMEWORK), post("2", text="a" * 300 + EXAM), post("3", text="a" * 300)])
        self.sync()
        self.assertEqual({post_id: topic for (_, post_id), (topic, _, _) in self.stored().items()},
                         {"1": "homework", "2": "exams", "3": "announcements"})

    def test_a_post_missing_from_the_previous_read_was_published_after_it(self):
        old = "2027-02-20T08:00:00Z"
        self.publish("c-math", coursework=[post("known", title="First title", created=old)])
        self.sync()
        first = self.now
        self.now += timedelta(hours=5)
        edited, just_before = first + timedelta(hours=2), first - timedelta(minutes=2)
        self.publish("c-math", coursework=[
            post("known", title="New title", created=old, updateTime=edited.isoformat()),
            post("new", title="New", created=(first + timedelta(hours=1)).isoformat()),
            post("lagged", title="Lagged", created=just_before.isoformat(), updateTime=just_before.isoformat()),
            post("draft", title="Was a draft", created=old, updateTime=edited.isoformat()),
            post("unclear", title="Unclear", created=old, updateTime=old),
        ])
        self.sync()
        self.assertEqual({key[1]: value[1:] for key, value in self.stored().items()}, {
            "known": ("New title", datetime(2027, 2, 20, 8, tzinfo=UTC)),
            "new": ("New", first + timedelta(hours=1)), "lagged": ("Lagged", just_before),
            "draft": ("Was a draft", edited), "unclear": ("Unclear", self.now),
        })
        self.now += timedelta(hours=1)
        self.publish("c-math", coursework=[post("draft", title="Was a draft", created=old)])
        self.sync()
        self.assertEqual({key[1]: value[2] for key, value in self.stored().items()}, {"draft": edited})

    def test_a_class_that_cannot_be_read_keeps_its_posts(self):
        self.publish("c-math", coursework=[post("1", title="Stored earlier")])
        self.publish("c-science", coursework=[post("2", "c-science", title="Old")])
        self.sync()
        first = self.now
        self.now += timedelta(hours=5)
        self.google.overrides["token-1", "courses/c-math/courseWorkMaterials"] = lambda request: httpx.Response(500)
        self.google.courses["token-1"][2]["courseState"] = "ARCHIVED"
        self.publish("c-science", coursework=[post("3", "c-science", title="New")])
        status, counts = self.sync()
        self.assertEqual(status, "partial")
        self.assertEqual(counts["classes"], {"read": 1, "unread": 2, "unread_by_reason": {"500": 1, "not_found": 1}})
        self.assertEqual([title for _, title, _ in self.stored().values()], ["Stored earlier"])
        self.assertEqual([title for _, title, _ in self.stored("Science").values()], ["New"])
        self.assertEqual(self.read_times(), {"math": first, "science": self.now})

    def test_unreadable_posts_are_never_stored_halfway(self):
        for bad in (post("1", title="No time", created=None), post("1", "c-science", title="Other course"),
                    post("", title="No ID"), post("x" * 65, title="Long ID")):
            with self.subTest(bad=bad["title"]):
                self.publish("c-math", coursework=[post("2", title="Fine"), bad])
                self.assertEqual(self.sync()[1]["classes"]["unread_by_reason"], {"invalid": 1})
                self.assertEqual((self.stored(), self.read_times()["math"]), ({}, None))

    def test_an_account_that_needs_linking_does_not_stop_the_others(self):
        self.google.courses["token-2"] = [course("c-math", "fakema1")]
        self.publish("c-math", coursework=[post("1", title="From account 2")])
        status, counts = self.sync(1, 2, access_token=tokens(failing=[1]))
        self.assertEqual((status, counts["accounts"]["1"]), ("partial", {"status": "reconnect_required"}))
        self.assertEqual(counts["classes"], {"read": 1, "unread": 2, "unread_by_reason": {"not_found": 2}})
        self.assertEqual(len(self.stored()), 1)
        self.assertEqual(self.sync(1, access_token=tokens(failing=[1]))[0], "failed")
        self.assertEqual(len(self.stored()), 1)

    def test_a_link_changed_during_the_read_and_a_later_read_both_win(self):
        self.publish("c-math", coursework=[post("1", title="Old course")])
        sync = self.syncer()
        class_id = self.client.get("/admin/classes").json()[0]["class_id"]
        self.save(row(5, "B", "Math", "fakema2"), SCIENCE, SEVENTH)
        self.assertFalse(sync.store(class_id, course_key(link("fakema1")), self.now, []))
        self.assertFalse(sync.store(999, course_key(link("fakema1")), self.now, []))
        self.assertIsNone(self.read_times()["math"])

        self.save(MATH, SCIENCE, SEVENTH)
        self.sync()
        self.assertTrue(sync.store(class_id, course_key(link("fakema1")), self.now - timedelta(minutes=1), []))
        self.assertEqual((len(self.stored()), self.read_times()["math"]), (1, self.now))

    def test_two_sections_may_share_one_course(self):
        shared = row(1, "A", "Math", "fakema1")
        self.save(MATH, shared)
        self.publish("c-math", coursework=[post("1", title="Shared")])
        self.assertEqual(self.sync()[1]["classes"]["read"], 2)
        self.assertEqual(self.stored("Math", "5"), self.stored("Math", "1"))
        self.assertEqual(len(self.google.post_requests("c-math")), 3)

    def test_posts_leave_with_their_class_or_its_course(self):
        self.publish("c-math", coursework=[post("1", title="Math")])
        self.publish("c-science", coursework=[post("2", "c-science", title="Science")])
        self.sync()
        # A new code for the same course keeps its posts.
        same_course = [*SCIENCE[:3], link("fakesc1").replace("cjc=fakesc1", "cjc=fakesc9"), "fakesc9"]
        self.save(row(5, "B", "Math", "fakema2"), same_course)
        self.assertEqual((self.stored(), len(self.stored("Science"))), ({}, 1))
        self.assertEqual(self.read_times(), {"math": None, "science": self.now})
        self.save(MATH)
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(ClassPost)).all(), [])

    def test_the_same_course_is_recognized_in_differently_written_links(self):
        base = "https://classroom.google.com/c/"
        for text in ("NTAx", "NTAx/", "NTAx?cjc=abc12", "NTAx%3D%3D", "NTAx==", "NTAx/a/1/details"):
            self.assertEqual(course_key(base + text), "NTAx")
        self.assertNotEqual(course_key(base + "ntax"), "NTAx")

    def test_the_exit_code_says_whether_another_attempt_may_help(self):
        def answer(status):
            return lambda request: httpx.Response(status)

        path = "courses/c-math/announcements"
        self.google.courses["token-1"][2]["courseState"] = "ARCHIVED"
        for reason, override in (("archived", None), ("closed", answer(403)), ("deleted", answer(404))):
            with self.subTest(reason=reason):
                self.google.overrides = {("token-1", path): override} if override else {}
                self.assertEqual(run_sync(self.syncer(), [1], io.StringIO()), 3)
        self.google.overrides = {("token-1", path): answer(503)}
        self.assertEqual(run_sync(self.syncer(), [1], io.StringIO()), 1)
        # Without account 1, its classes look as if they were archived.
        self.google.overrides, self.google.courses["token-2"] = {}, [course("c-math", "fakema1")]
        self.assertEqual(run_sync(self.syncer(tokens(failing=[1])), [1, 2], io.StringIO()), 1)
        self.assertEqual(run_sync(self.syncer(tokens(failing=[1])), [1], io.StringIO()), 1)
        # Not one class is found, for example after an upload with wrong links.
        self.google.courses["token-1"] = [course("c-other", "fakeot1")]
        self.assertEqual(run_sync(self.syncer(), [1], io.StringIO()), 1)

    def test_the_command_records_the_run_and_prints_only_counts(self):
        self.publish("c-math", coursework=[post("1", title="Secret title")])
        output = io.StringIO()
        self.assertEqual(run_sync(self.syncer(), [1], output), 0)
        for expected in ("Run status: succeeded", "Linked classes: 3 read, 0 not read", "not read: 1",
                         "Stored posts: 1 homework, 0 lessons, 0 announcements about exams, 0 other announcements"):
            self.assertIn(expected, output.getvalue())
        for private in ("Secret", "Math", "c-math", "FAKE", "classroom.google.com"):
            self.assertNotIn(private, output.getvalue())
        with self.sessions() as session:
            run = session.scalars(select(SyncRun)).one()
        self.assertEqual((run.kind, run.status), ("posts", "succeeded"))
        self.assertNotIn("Secret", str(run.counts))

        self.now += timedelta(days=365)
        with self.assertRaisesRegex(SyncError, "Nothing was read"):
            run_sync(self.syncer(), [1], output)
        with patch.dict(os.environ, {"ADMIN_SETUP_KEY": "", "SIGNIN_CLIENT_ID": ""}):
            self.assertEqual(main([], output), 2)
        self.assertIn("ADMIN_SETUP_KEY", output.getvalue())
