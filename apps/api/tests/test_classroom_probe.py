from io import StringIO
from unittest import TestCase

from app.classroom import ClassroomPost, ClassroomReadError
from app.classroom_probe import run_probe


class AccountProbeTests(TestCase):
    def test_batches_accounts_and_prints_only_counts(self):
        entries = iter(("1234", "secret-one", "5678", "secret-two", "9101", "secret-three"))
        output = StringIO()
        calls = []

        def read_posts(course_id, access_token):
            calls.append((course_id, access_token))
            return [
                ClassroomPost(
                    course_id, "a1", "announcement", None, "private text",
                    "2026-09-15T08:06:27Z", None, None, "https://classroom.google.com/example",
                )
            ]

        status = run_probe(
            3, read_input=lambda _prompt: next(entries), read_posts=read_posts, output=output
        )

        self.assertEqual(status, 0)
        self.assertEqual(calls, [("1234", "secret-one"), ("5678", "secret-two"), ("9101", "secret-three")])
        self.assertIn("Successful reads: 3/3", output.getvalue())
        self.assertIn("announcement: 1", output.getvalue())
        self.assertIn("Posts with scheduled times: 0", output.getvalue())
        for value in ("1234", "secret-one", "private text", "classroom.google.com"):
            self.assertNotIn(value, output.getvalue())

    def test_continues_after_one_account_fails(self):
        entries = iter(("1234", "fake-token-one", "5678", "fake-token-two"))
        output = StringIO()

        def read_posts(course_id, _access_token):
            if course_id == "1234":
                raise ClassroomReadError("private diagnostic")
            return []

        status = run_probe(
            2, read_input=lambda _prompt: next(entries), read_posts=read_posts, output=output
        )

        self.assertEqual(status, 1)
        self.assertIn("Read failed", output.getvalue())
        self.assertIn("Successful reads: 1/2", output.getvalue())
        self.assertNotIn("private diagnostic", output.getvalue())
