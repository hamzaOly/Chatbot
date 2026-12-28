import io
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import update

from app.homework import summary_window
from app.models import UserSession
from app.sync_demo import demo_time, main
from db_support import TEST_URL
from test_classes import ClassCase, link, row
from test_families import MAYA
from test_posts import at

COURSE_LINK = link("fakema1").partition("?")[0]


class SyncDemoTests(ClassCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "classroom.json"
        self.save(row(5, "B", "Math", "fakema1"), row(5, "B", "Science", "fakesc1"))
        self.child_path = self.child(MAYA).removesuffix("/classes")
        with self.sessions.begin() as session:
            # One test continues on the next day, and an administrator's session lasts 12 hours.
            session.execute(update(UserSession).values(expires_at=self.now + timedelta(days=2)))
        self.enterContext(patch("app.sync_demo.load_cipher", return_value=self.cipher))
        self.enterContext(patch.dict("os.environ", {"DATABASE_URL": TEST_URL}))

    def run_file(self, content):
        self.path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        output = io.StringIO()
        return main([str(self.path)], output, now=lambda: self.now), output.getvalue()

    def titles(self, topic="homework", part="assignments"):
        return [item["title"] for item in self.as_parent("GET", f"{self.child_path}/{topic}").json()[part]]

    def test_posts_without_a_time_appear_in_the_summary_shown_now(self):
        for now, expected in ((at(1, 12), at(1, 12)), (at(1, 20), at(1, 17, 59)), (at(2, 8), at(1, 17, 59)),
                              (at(4, 23), at(4, 23)), (at(5, 8), at(4, 23, 59))):
            self.assertEqual(demo_time(now), expected)
        for days_off in ((), (1,), (2, 3), (4, 7)):
            for hours in range(24 * 9):
                now = at(1, 0) + timedelta(hours=hours)
                _, start, end = summary_window(now, {at(day, 0).date() for day in days_off})
                self.assertTrue(start <= demo_time(now) < end and demo_time(now) <= now, (now, days_off))

    def test_the_file_is_filtered_by_class_and_answered_from_the_database(self):
        self.now = at(1, 20)
        course = {"name": "Mathematics 5 B", "alternateLink": COURSE_LINK, "courseWork": [{"title": "Exercises"}],
                  "announcements": [{"text": "Today we studied fractions"}]}
        other = {"name": "Mathematics 6 C", "alternateLink": link("fakeot1"), "courseWork": [{"title": "Other class"}]}
        status, output = self.run_file({"courses": [course, other]})
        self.assertEqual(status, 3)  # The science class is not in the file.
        self.assertIn("Linked classes: 1 read, 1 not read (not_found 1)", output)
        self.assertIn("without a class link, not read: 1", output)
        self.assertEqual((self.titles(), self.titles("lessons"), self.titles("lessons", "announcements")),
                         (["Exercises"], [], ["Today we studied fractions"]))

        self.now += timedelta(minutes=10)
        course["courseWork"] += [{"title": "Added later"}, {"title": "Draft", "state": "DRAFT"},
                                 {"title": "Tomorrow", "creationTime": "2027-03-01T19:00:00+03:00"}]
        science = {"alternateLink": link("fakesc1"), "courseWorkMaterial": [{"title": "Plants"}]}
        self.assertEqual(self.run_file({"courses": [course, science]})[0], 0)
        self.assertEqual(sorted(self.titles()), ["Added later", "Exercises"])
        self.assertEqual((self.titles("lessons"), self.titles(part="announcements")),
                         (["Plants"], ["Today we studied fractions"]))

        # On another day the same file counts as published again.
        self.now = at(2, 10)
        self.assertEqual(self.titles(), ["Tomorrow"])
        self.assertEqual(self.run_file({"courses": [course, science]})[0], 0)
        self.assertEqual(sorted(self.titles()), ["Added later", "Exercises", "Tomorrow"])

    def test_mistakes_in_the_file_are_explained_and_store_nothing(self):
        course = {"alternateLink": COURSE_LINK}
        for content, message in (
            ('{"courses": [\n{"name": "a",,}]}', "near line 2"), ("[]", '"courses" list'),
            ({"courses": {}}, "list of objects"),
            ({"courses": [{"name": "No link"}]}, "Course 1 has no alternateLink"),
            ({"courses": [{**course, "homework": []}]}, "unknown name: homework"),
            ({"courses": [{**course, "courseWork": [{"title": "x", "date": "today"}]}]}, "unknown name: date"),
            ({"courses": [{**course, "courseWork": [{}]}]}, 'needs a "title"'),
            ({"courses": [{**course, "announcements": "text"}]}, 'needs a "text"'),
            ({"courses": [{**course, "courseWork": [{"title": "x", "creationTime": "Sunday"}]}]}, "creationTime"),
        ):
            with self.subTest(message=message):
                status, output = self.run_file(content)
                self.assertEqual(status, 2)
                self.assertIn(message, output)
        self.assertEqual(main([str(self.path.with_name("missing.json"))], io.StringIO()), 2)
        self.assertEqual(self.as_parent("GET", f"{self.child_path}/homework").json()["status"], "unverified")
