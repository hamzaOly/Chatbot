import io
import stat
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import httpx
from openpyxl import load_workbook

from app.class_file import Course, build_workbook, guess, main
from app.classes import check_class_rows
from app.crypto import Secret
from app.reader_accounts import ReconnectRequired
from app.student_list import read_rows


def course(name, section="", code="fakecod1", link="https://classroom.google.com/c/FAKE"):
    return Course(name, section, link, code)


class GuessTests(unittest.TestCase):
    def test_reads_common_class_names(self):
        for name, section, expected in (
            ("Math 5 B", "", ("5", "B", "Math")),
            ("Math 5B", "", ("5", "B", "Math")),
            ("Science - Grade 7 (A)", "7 A", ("7", "A", "Science")),
            ("Arts", "KG2 B", ("KG2", "B", "Arts")),
            ("KG 1 - C Social Studies", "", ("KG1", "C", "Social Studies")),
            ("Math \u0665 \u0623", "", ("5", "\u0623", "Math")),
            # The grade in words: the fifth, the second, and the twelfth, with the word for grade.
            ("Math \u0627\u0644\u0635\u0641 \u0627\u0644\u062e\u0627\u0645\u0633 \u0628", "", ("5", "\u0628", "Math")),
            ("Math \u0627\u0644\u062b\u0627\u0646\u064a \u0628", "", ("2", "\u0628", "Math")),
            ("Math \u0627\u0644\u062b\u0627\u0646\u064a \u0639\u0634\u0631 \u0628", "", ("12", "\u0628", "Math")),
            ("Math \u0627\u0644\u062d\u0627\u062f\u064a \u0639\u0634\u0631 \u0628", "", ("11", "\u0628", "Math")),
            # The same words without the article: fifth, twelfth, and eleventh.
            ("Math \u062e\u0627\u0645\u0633 \u0628", "", ("5", "\u0628", "Math")),
            ("Math \u062b\u0627\u0646\u064a \u0639\u0634\u0631 \u0628", "", ("12", "\u0628", "Math")),
            ("Math \u062d\u0627\u062f\u064a \u0639\u0634\u0631 \u0628", "", ("11", "\u0628", "Math")),
            ("Math Fifth Grade B", "", ("5", "B", "Math")),
            # The subject is in the section field only when the name has none.
            ("First Grade A", "Social Studies", ("1", "A", "Social Studies")),
            ("Twelfth Grade", "12 (B) Science", ("12", "B", "Science")),
            ("Math 5 B", "Room 5", ("5", "B", "Math")),
            # The same section in both alphabets.
            ("Math 5 A", "\u0623", ("5", "A", "Math")),
        ):
            with self.subTest(name=ascii(name), section=section):
                row = guess(course(name, section))
                self.assertEqual((row.grade, row.section, row.subject), expected)

    def test_leaves_unclear_parts_empty(self):
        for name, section, expected in (
            ("Math 5 B", "6 B", ("", "B", "Math")), ("Math 5 A", "B", ("5", "", "Math")),
            ("Math 5 B 2027", "", ("", "B", "Math")), ("Teachers room", "", ("", "", "Teachers room")),
            ("5 B", "", ("5", "B", "")), ("", "", ("", "", "")),
            ("First Grade A", "Second Grade Math", ("", "A", "Math")), ("Fifth Grade A", "", ("5", "A", "")),
            ("Math 5 A", "\u0628", ("5", "", "Math")),
        ):
            with self.subTest(name=name, section=section):
                row = guess(course(name, section))
                self.assertEqual((row.grade, row.section, row.subject), expected)


class ClassFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "classes.xlsx"
        self.requests = []
        self.listed = {
            "token-1": [self.item("1", "Math 5 B"), self.item("2", "=SUM", code=None)],
            "token-2": [self.item("1", "Math 5 B", code="FAKEMATH"), self.item("3", "Science 7 A", code="fakescie")],
        }

    @staticmethod
    def item(course_id, name, code=None):
        found = {"id": course_id, "name": name, "alternateLink": f"https://classroom.google.com/c/FAKE{course_id}"}
        return found | ({"enrollmentCode": code} if code else {})

    def handle(self, request):
        self.requests.append(request)
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if self.listed.get(token) == "refused":
            return httpx.Response(403, json={})
        return httpx.Response(200, json={"courses": self.listed.get(token, [])})

    def run_command(self, path=None, access_token=lambda number: Secret(f"token-{number}")):
        output = io.StringIO()
        status = main([str(path or self.path)], output, access_token, httpx.MockTransport(self.handle))
        return status, output.getvalue()

    def test_writes_a_private_file_that_the_import_accepts_after_review(self):
        status, output = self.run_command()
        self.assertEqual((status, output), (0, "Wrote 3 classes. 1 rows at the top need attention.\n"))
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        sheet = load_workbook(self.path).active
        self.assertEqual([cell.value for cell in sheet[2]],
                         [None, None, "SUM", "https://classroom.google.com/c/FAKE2", None, "=SUM", None, None])
        # The teacher's columns are for the owner to fill, so empty ones are not marked as unclear.
        self.assertEqual([cell.fill.fill_type for cell in sheet[2]], ["solid", "solid", None, None, "solid", *[None] * 3])
        self.assertEqual(sheet["F2"].data_type, "s")
        self.assertEqual([cell.value for cell in sheet[3]], [
            "5", "B", "Math", "https://classroom.google.com/c/FAKE1?cjc=fakemath", "fakemath", "Math 5 B", None, None])

        rows = read_rows(self.path.read_bytes())
        self.assertEqual([problem.row for problem in check_class_rows(rows).problems], [2])
        reviewed = check_class_rows([rows[0], *rows[2:]])
        self.assertEqual((reviewed.problems, [item.subject for item in reviewed.classes]), ([], ["Math", "Science"]))
        filled = [*rows[2][1][:6], "Fake Teacher", "teacher@example.test"]
        listed, = check_class_rows([rows[0], (2, filled)]).classes
        self.assertEqual((listed.teacher, listed.teacher_email), ("Fake Teacher", "teacher@example.test"))

        self.assertEqual({request.method for request in self.requests}, {"GET"})
        self.assertEqual({request.url.path for request in self.requests}, {"/v1/courses"})
        self.assertEqual({request.url.params["courseStates"] for request in self.requests}, {"ACTIVE"})

    def test_a_partial_read_writes_nothing(self):
        self.listed["token-3"] = "refused"
        self.assertEqual(self.run_command(), (1, "Account 3 could not be read completely. No file was written.\n"))

        def unlinked(number):
            raise ReconnectRequired(number)

        self.assertEqual(self.run_command(access_token=unlinked)[0], 1)
        self.assertFalse(self.path.exists())

    def test_never_replaces_a_file_and_checks_the_name_before_reading(self):
        self.path.write_text("keep")
        self.assertIn("already exists", self.run_command()[1])
        self.assertEqual(self.path.read_text(), "keep")
        self.assertIn(".xlsx", self.run_command(self.path.with_suffix(".csv"))[1])
        self.assertEqual(self.requests, [])

    def test_repeated_classes_come_first_side_by_side_and_are_marked(self):
        other_alphabet = "Math 5 \u0623"
        content, unclear = build_workbook([
            course("Science 5 A"), course(other_alphabet), course("Music 5 A", code=""), course("Math 5 A"),
            course("Math 5 B"),
        ])
        sheet = load_workbook(BytesIO(content)).active
        rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2)]
        self.assertEqual([row[5] for row in rows],
                         ["Math 5 A", other_alphabet, "Music 5 A", "Science 5 A", "Math 5 B"])
        self.assertEqual(unclear, 3)
        marked = [[cell.fill.fgColor.rgb[-6:] == "F8CBAD" for cell in row] for row in sheet.iter_rows(min_row=2)]
        self.assertEqual(marked, [*[[True] * 3 + [False] * 5] * 2, *[[False] * 8] * 3])
        # The import refuses the pair, and accepts the file after one of them is deleted.
        listed = [(number, row) for number, row in enumerate([["Heading"] * 8, *rows[:2], *rows[3:]], start=1)]
        problem, = check_class_rows(listed).problems
        self.assertEqual((problem.codes, problem.row, problem.same_as_row), (["class_duplicate"], 3, 2))
        self.assertEqual(check_class_rows([listed[0], *listed[2:]]).problems, [])

    def test_a_class_with_anything_missing_needs_attention(self):
        for name in ("Math B", "Math 5", "5 B"):
            self.assertEqual(build_workbook([course(name), course("Science 5 B")])[1], 1, name)
        content, unclear = build_workbook([course("Math 5 B", code="")])
        self.assertEqual(unclear, 1)
        self.assertEqual(load_workbook(BytesIO(content)).active["D2"].value, "https://classroom.google.com/c/FAKE")
