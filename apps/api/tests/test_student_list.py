import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from cryptography.fernet import Fernet
from openpyxl import Workbook
from sqlalchemy import select, text

from app.crypto import TokenCipher
from app.models import AuditEvent, Family, FamilyChild, Section, Student, Term
from app.names import NameIndex
from app.student_list import (
    ListedStudent, StudentListError, StudentLists, check_rows, count_sections, main, parse_class, parse_grade,
    read_file, read_rows,
)
from db_support import MigratedDatabaseCase
from test_names import arabic

HEADINGS = ["Full name", "Grade", "Section"]
MAYA = "Maya Sami Omar Fakename"
OMAR = "Omar Sami Omar Fakename"
LINA = "Lina Adam Noor Fakename"


class WorkbookCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, *rows, headings=HEADINGS, other_sheet=None):
        workbook = Workbook()
        for row in ([headings] if headings else []) + list(rows):
            workbook.active.append(row)
        workbook.create_sheet("Empty")
        if other_sheet:
            workbook.create_sheet("More").append(other_sheet)
        path = self.folder / "list.xlsx"
        workbook.save(path)
        return path


class CheckTests(WorkbookCase):
    def check(self, *rows, **options):
        return check_rows(read_rows(read_file(self.write(*rows, **options))))

    def test_accepts_a_clean_list_and_counts_shared_names(self):
        checked = self.check([MAYA, 5, "B"], [None, None, None], [f"  {MAYA.upper()} ", 6.0, "A"], [LINA, "kg 1", "A"])
        self.assertEqual(checked.problems, [])
        self.assertEqual([(item.grade, item.section) for item in checked.students],
                         [("5", "B"), ("6", "A"), ("KG1", "A")])
        self.assertEqual(checked.shared_names, 1)
        self.assertNotIn("Maya", repr(checked))

    def test_reports_each_bad_row_by_number_without_names(self):
        checked = self.check(
            [MAYA, 5, "B"], ["Maya Sami", 5, "B"], [None, 5, "B"], [LINA, 13, "B"], [LINA, 5, None],
            [f"{LINA} 0790000000", 5, "B"], [LINA, 5, "B", "0790000000"], [MAYA, "05", "b"],
        )
        self.assertEqual([str(problem).split(":")[0] for problem in checked.problems],
                         [f"Row {number}" for number in range(3, 10)])
        report = " ".join(map(str, checked.problems))
        for expected in ("fewer than 4", "is empty", "1 to 12", "section is empty", "numbers or symbols",
                         "only three columns", "earlier row, row 2"):
            self.assertIn(expected, report)
        for private in ("Maya", "Lina", "079"):
            self.assertNotIn(private, report)

    def test_accepts_the_grade_and_section_in_one_column(self):
        beh = arabic("b")
        checked = self.check([MAYA, f"KG2 {beh}"], [OMAR, "5 B"], [LINA, "B 10"], headings=["Name", "Grade, section"])
        self.assertEqual(checked.problems, [])
        self.assertEqual([(item.grade, item.section) for item in checked.students],
                         [("KG2", beh), ("5", "B"), ("10", "B")])

        checked = self.check([MAYA, "KG2 A / KG2 B"], [OMAR, "Fifth B"], [LINA, 5], [LINA, None],
                             headings=["Name", "Class"])
        self.assertEqual([problem.codes for problem in checked.problems],
                         [["two_sections"], ["class_invalid"], ["class_invalid"], ["class_invalid"]])
        with self.assertRaisesRegex(StudentListError, "headings"):
            self.check([MAYA, "KG2 B"], headings=None)

    def test_a_section_is_the_same_in_both_alphabets(self):
        checked = self.check([MAYA, 5, "A"], [OMAR, 5, arabic("A")], [LINA, 5, "B"], [MAYA, 5, arabic("A")])
        self.assertEqual([(item.row, item.codes, item.same_as_row) for item in checked.problems],
                         [(5, ["duplicate"], 2)])
        self.assertEqual([item.students for item in count_sections(checked.students)], [2, 1])

    def test_class_cells(self):
        for value, expected in (("KG 2 B", ("KG2", "B")), ("  12   A1 ", ("12", "A1")), ("13 B", "class_invalid"),
                                ("KG2 B / x", "class_invalid"), ("/", "class_invalid"), ("KG2", "class_invalid")):
            self.assertEqual(parse_class(value), expected, value)

    def test_refuses_unusable_files(self):
        cases = {
            "headings": lambda: self.write([MAYA, 5, "B"], headings=None),
            "no students": lambda: self.write(),
            "exactly one sheet": lambda: self.write([MAYA, 5, "B"], other_sheet=["x"]),
            "a class links file": lambda: self.write([5, "B", "Math", "https://classroom.google.com/c/FAKE", "fake1"]),
        }
        for message, make in cases.items():
            with self.subTest(message), self.assertRaisesRegex(StudentListError, message):
                check_rows(read_rows(read_file(make())))
        fake = self.folder / "fake.xlsx"
        fake.write_text("not a workbook", encoding="utf-8")
        for path in (fake, self.folder / "missing.xlsx"):
            with self.assertRaisesRegex(StudentListError, "could not be opened"):
                read_rows(read_file(path))

    def test_grades(self):
        digits = "\N{ARABIC-INDIC DIGIT ONE}\N{ARABIC-INDIC DIGIT ZERO}"
        for value, expected in ((5, "5"), ("05", "5"), (digits, "10"), ("kg2", "KG2"), (0, None), (5.5, None),
                                ("five", None), (None, None), (True, None)):
            self.assertEqual(parse_grade(value), expected, value)


class ImportTests(WorkbookCase, MigratedDatabaseCase):
    def setUp(self):
        super().setUp()
        self.cipher = TokenCipher(Fernet.generate_key())
        self.lists = StudentLists(self.cipher, NameIndex(b"k" * 32), self.sessions)
        self.lists.set_term("Fake term", date(2027, 1, 31), date(2027, 6, 15))

    def run_command(self, *argv, answer="yes"):
        output, self.prompts = io.StringIO(), []
        code = main([str(value) for value in argv], output, self.lists,
                    ask=lambda prompt: self.prompts.append(prompt) or answer)
        return code, output.getvalue()

    def stored(self):
        with self.sessions() as session:
            rows = session.execute(select(Student, Section).join(Section, Section.id == Student.section_id))
            return sorted(
                (self.cipher.decrypt(student.encrypted_name).value, section.grade, section.name)
                for student, section in rows
            )

    def ids(self):
        with self.sessions() as session:
            return {self.cipher.decrypt(item.encrypted_name).value: item.id for item in session.scalars(select(Student))}

    def test_import_saves_only_after_confirmation(self):
        path = self.write([MAYA, 5, "B"], [LINA, 6, "A"])
        code, output = self.run_command("check", path)
        self.assertEqual((code, self.prompts, self.stored()), (0, [], []))
        self.assertIn("Added 2, moved 0, unchanged 0, removed 0", output)
        self.assertEqual(self.run_command("import", path, answer="no")[0], 1)
        self.assertEqual(self.stored(), [])

        code, output = self.run_command("import", path)
        self.assertEqual(code, 0)
        self.assertEqual(self.stored(), [(LINA, "6", "A"), (MAYA, "5", "B")])
        self.assertIn("Grade 5, section B: 1", output)
        self.assertNotIn("Maya", output)

    def test_a_file_with_a_problem_changes_nothing(self):
        self.run_command("import", self.write([MAYA, 5, "B"]))
        code, output = self.run_command("import", self.write([LINA, 5, "B"], [OMAR, 99, "B"]))
        self.assertEqual((code, self.prompts), (1, []))
        self.assertIn("Row 3", output)
        self.assertEqual(self.stored(), [(MAYA, "5", "B")])

    def test_update_keeps_the_child_when_the_section_or_spelling_changes(self):
        first, variant = arabic("sarT AHmd ebd allh"), arabic("sarh aHmd ebd allh")
        self.run_command("import", self.write([first, 5, arabic("A")], [LINA, 6, "A"], [OMAR, 6, "A"]))
        before = self.ids()
        with self.sessions.begin() as session:
            term_id = session.scalar(select(Term.id))
            session.add(Family(id=1, term_id=term_id, seats=2))
            session.flush()
            session.add_all([FamilyChild(family_id=1, student_id=before[first]),
                             FamilyChild(family_id=1, student_id=before[LINA])])

        code, output = self.run_command("import", self.write([variant, 6, "a"], [OMAR, 6, "A"]))
        self.assertEqual(code, 0)
        self.assertIn("Added 0, moved 1, unchanged 1, removed 1", output)
        self.assertIn("1 removed students are linked to families", output)
        self.assertEqual(self.ids()[variant], before[first])
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(FamilyChild.student_id)).all(), [before[first]])
            self.assertEqual(len(session.scalars(select(Section)).all()), 2)

    def test_a_list_in_the_other_alphabet_keeps_the_sections(self):
        self.run_command("import", self.write([MAYA, 5, "B"], [OMAR, 5, "A"]))
        code, output = self.run_command("import", self.write([MAYA, 5, arabic("b")], [OMAR, 5, arabic("A")]))
        self.assertEqual(code, 0)
        self.assertIn("Added 0, moved 0, unchanged 2, removed 0", output)
        self.assertEqual(self.stored(), [(MAYA, "5", "B"), (OMAR, "5", "A")])

    def test_a_shared_name_never_transfers_a_family_to_another_student(self):
        self.run_command("import", self.write([MAYA, 5, "A"], [MAYA, 5, "B"]))
        with self.sessions() as session:
            before = set(session.scalars(select(Student.id)))
        _, output = self.run_command("import", self.write([MAYA, 5, "A"], [MAYA, 6, "C"]))
        self.assertIn("Added 1, moved 0, unchanged 1, removed 1", output)
        self.assertIn("1 full names are shared", output)
        with self.sessions() as session:
            self.assertEqual(len(before & set(session.scalars(select(Student.id)))), 1)

    def test_names_never_reach_the_database_audit_or_sql_logs_readable(self):
        path = self.write([MAYA, 5, "B"])
        with self.assertLogs("sqlalchemy.engine.Engine", level="INFO") as logs:
            self.run_command("import", path)
        with self.engine.connect() as connection:
            row = connection.execute(text("SELECT encrypted_name, name_hash FROM student")).one()
        self.assertNotIn(b"Maya", bytes(row[0]))
        self.assertNotIn("Maya", "\n".join(logs.output))
        with self.sessions() as session:
            event = session.scalars(select(AuditEvent).where(AuditEvent.action == "import_students")).one()
        self.assertEqual(event.details["added"], 1)
        self.assertNotIn("Maya", json.dumps(event.details))

    def test_a_list_changed_after_the_preview_is_not_overwritten(self):
        maya, lina = ListedStudent("5", "B", MAYA), ListedStudent("5", "B", LINA)
        expected = self.lists.preview([maya])
        self.lists.replace([lina], self.lists.preview([lina]))
        with self.assertRaisesRegex(StudentListError, "changed"):
            self.lists.replace([maya], expected)
        self.assertEqual([row[0] for row in self.stored()], [LINA])

    def test_each_term_has_its_own_list(self):
        path = self.write([MAYA, 5, "B"])
        self.run_command("import", path)
        code, _ = self.run_command("term", "Next term", "2027-09-01", "2028-01-15")
        self.assertEqual(code, 0)
        self.assertIn("Added 1", self.run_command("import", path)[1])
        self.assertEqual(len(self.stored()), 2)
        self.assertEqual(self.run_command("term", "Bad", "2027-09-01", "2027-01-15")[0], 1)
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(Term.name).where(Term.is_current)).all(), ["Next term"])

    def test_import_needs_a_current_term(self):
        with self.sessions.begin() as session:
            session.execute(text("DELETE FROM term"))
        code, output = self.run_command("import", self.write([MAYA, 5, "B"]))
        self.assertEqual(code, 1)
        self.assertIn("Set the current term first", output)
