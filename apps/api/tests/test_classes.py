import json
from dataclasses import asdict

from sqlalchemy import select

from app.classes import Classes
from app.models import AuditEvent, ClassInvite, Enrollment
from app.retention import Retention
from app.student_list import StudentListError
from test_admin import ORIGIN, AdminCase, workbook
from test_families import LINA, MAYA, OMAR, OTHER, STUDENTS
from test_names import arabic

HEADINGS = ["Grade", "Section", "Subject", "Link", "Code"]


def link(code):
    return f"https://classroom.google.com/c/FAKE{code}?cjc={code}"


def row(grade, section, subject, code):
    return [grade, section, subject, link(code), code]


MATH, SCIENCE = row(5, "B", "Math", "fakema1"), row(5, "B", "Science", "fakesc1")
OTHER_SECTION = row(7, "A", "Math", "fakema7")
TEACHER, EMAIL = "Fake Teacher", "teacher@example.test"


class ClassCase(AdminCase):
    def setUp(self):
        super().setUp()
        self.classes = Classes(self.families)

    def check(self, *rows, headings=HEADINGS):
        return self.client.post(
            "/admin/classes/check", content=workbook(*rows, headings=headings), headers=ORIGIN)

    def save(self, *rows):
        changes = self.check(*rows).json()["changes"]
        reply = self.client.post(
            "/admin/classes/import", content=workbook(*rows, headings=HEADINGS), params=changes, headers=ORIGIN)
        self.assertEqual(reply.status_code, 200, reply.text)
        return changes

    def as_parent(self, method, path, body=None, user=1):
        return self.client.request(
            method, path, json=body, headers={"Authorization": f"Bearer session-{user}"})

    def child(self, name=MAYA, seats=1):
        """A family with one confirmed child, as the path of its classes."""
        family = self.families.create(seats)
        self.submit(family.token, 1, name)
        return f"/children/{self.families.children_of(1)[0].id}/classes"


class ClassImportTests(ClassCase):
    def test_import_after_confirmation_updates_and_removes(self):
        self.assertEqual(self.save(MATH, SCIENCE, OTHER_SECTION),
                         {"added": 3, "updated": 0, "unchanged": 0, "removed": 0})
        listed = self.client.get("/admin/classes")
        self.assertEqual([(item["grade"], item["section"], item["subject"]) for item in listed.json()],
                         [("5", "B", "Math"), ("5", "B", "Science"), ("7", "A", "Math")])
        self.assertNotIn("fakema1", listed.text)
        self.assertEqual(self.save(SCIENCE, row(5, "B", "Math", "fakema2")),
                         {"added": 0, "updated": 1, "unchanged": 1, "removed": 1})
        self.assertEqual([item["subject"] for item in self.client.get("/admin/classes").json()], ["Science", "Math"])

        stale = self.client.post(
            "/admin/classes/import", content=workbook(MATH, headings=HEADINGS), headers=ORIGIN,
            params={"added": 9, "updated": 0, "unchanged": 0, "removed": 0})
        self.assertEqual((stale.status_code, stale.json()["detail"]), (409, {"code": "list_changed"}))
        with self.sessions() as session:
            stored = session.scalars(select(ClassInvite)).all()
            events = json.dumps([event.details for event in session.scalars(select(AuditEvent))])
        self.assertEqual(len(stored), 2)
        for item in stored:
            self.assertNotIn(b"fake", item.encrypted_link.lower() + item.encrypted_code.lower())
        self.assertNotIn("fake", events)

    def test_the_grade_and_section_may_share_a_column(self):
        reply = self.check(["5 B", "Math", link("fakema1"), "FAKEMA1"], headings=["Class", *HEADINGS[2:]])
        self.assertEqual((reply.json()["problems"], reply.json()["changes"]["added"]), ([], 1))

    def test_the_section_letter_may_be_from_the_other_alphabet(self):
        beh = arabic("b")
        self.assertEqual(self.save(row(5, beh, "Math", "fakema1"), SCIENCE)["added"], 2)
        # The section keeps the name that the student list gave it.
        self.assertEqual({item["section"] for item in self.client.get("/admin/classes").json()}, {"B"})
        self.assertEqual(self.check(MATH, row(5, beh, "Math", "fakema9")).json()["problems"],
                         [{"row": 3, "codes": ["class_duplicate"], "same_as_row": 2}])

    def test_bad_rows_are_reported_without_their_content(self):
        for change, codes in (
            ({0: 99}, ["grade_invalid"]), ({1: None}, ["section_invalid"]), ({2: "-"}, ["subject_invalid"]),
            ({4: "no"}, ["code_invalid", "code_mismatch"]), ({4: "another1"}, ["code_mismatch"]),
            ({1: "Z"}, ["section_unknown"]),
            ({3: "http://classroom.google.com/c/a"}, ["link_invalid"]),
            ({3: "https://classroom.google.com/c/?cjc=fakema1"}, ["link_invalid"]),
            ({3: "https://classroom.google.com.evil.test/c/a"}, ["link_invalid"]),
            ({3: "https://user@classroom.google.com/c/a"}, ["link_invalid"]),
            ({3: "https://[bad/c/a"}, ["link_invalid"]),
            ({3: "javascript:alert(1)"}, ["link_invalid"]),
        ):
            with self.subTest(change=change):
                bad = [change.get(index, value) for index, value in enumerate(MATH)]
                reply = self.check(SCIENCE, bad)
                self.assertEqual(reply.json(), {
                    "problems": [{"row": 3, "codes": codes, "same_as_row": None}], "changes": None,
                    "without_teacher": None})
        double = self.check(MATH, row(5, "b", "MATH", "fakema9")).json()["problems"]
        self.assertEqual(double, [{"row": 3, "codes": ["class_duplicate"], "same_as_row": 2}])
        # A class name and empty teacher columns may follow.
        self.assertEqual(self.check([*MATH, "Class name"], headings=[*HEADINGS, "Name", "Teacher", "Email"])
                         .json()["problems"], [])
        self.assertEqual(self.check([*MATH, "Class name", "Teacher", None, "extra"]).json()["problems"][0]["codes"],
                         ["class_columns"])
        for rows, headings, code in (([], HEADINGS, "no_classes"), ([SCIENCE], MATH, "class_headings")):
            self.assertEqual(self.check(*rows, headings=headings).json()["detail"], {"code": code})
        self.assertEqual(self.client.get("/admin/classes").json(), [])

    def test_a_file_in_the_wrong_section_is_named_instead_of_its_rows(self):
        for rows, headings in (([[MAYA, 5, "B"], ["Maya Fakename", 5, "B"]], ("Name", "Grade", "Section")),
                               ([[MAYA, "5 B"]], ("Name", "Class"))):
            reply = self.check(*rows, headings=headings)
            self.assertEqual((reply.status_code, reply.json()["detail"]), (409, {"code": "student_list_file"}))
        for rows, headings in (([MATH, SCIENCE], HEADINGS),
                               ([["5 B", *MATH[2:]]], ["Class", *HEADINGS[2:]])):
            reply = self.upload("check", workbook(*rows, headings=headings))
            self.assertEqual((reply.status_code, reply.json()["detail"]), (409, {"code": "class_links_file"}))
        # A class links file without its links is not taken for a student list.
        self.assertEqual(self.check([*MATH[:3], None, MATH[4]]).json()["problems"][0]["codes"], ["link_invalid"])
        self.assertEqual(self.check(MATH[:3]).json()["problems"][0]["row"], 2)


class TeacherColumnTests(ClassCase):
    def listed(self):
        return [(item["subject"], item["teacher"], item["teacher_email"], item["teacher_active"])
                for item in self.client.get("/admin/classes").json()]

    def test_the_teacher_follows_the_code_in_every_layout(self):
        for headings, start, extra, teacher in (
            (HEADINGS, MATH, [TEACHER, EMAIL], TEACHER),
            (HEADINGS, MATH, ["Math 5 B", TEACHER, EMAIL], TEACHER),
            (HEADINGS, MATH, [EMAIL], ""),
            (["Class", *HEADINGS[2:]], ["5 B", *MATH[2:]], [TEACHER, EMAIL], TEACHER),
            (["Class", *HEADINGS[2:]], ["5 B", *MATH[2:]], ["Math 5 B", TEACHER, EMAIL], TEACHER),
            # Arabic sheets can add invisible marks, and Excel can keep the kind of link.
            (HEADINGS, MATH, [TEACHER, f"\u200f{EMAIL}\u200e "], TEACHER),
            (HEADINGS, MATH, [TEACHER, f"mailto:{EMAIL}"], TEACHER),
        ):
            with self.subTest(extra=extra, columns=len(headings)):
                rows = [(1, [*headings, "More"]), (2, [*start, *extra])]
                checked = self.classes.check(rows)
                self.assertEqual(checked.problems, [])
                item, = checked.classes
                self.assertEqual((item.grade, item.section, item.teacher, item.teacher_email), ("5", "B", teacher, EMAIL))
        text = repr(checked)
        self.assertNotIn(EMAIL, text)
        self.assertNotIn(TEACHER, text)

    def test_bad_teacher_cells_are_reported(self):
        for extra, code in (([TEACHER, "teacher@school"], "teacher_email_invalid"),
                            ([TEACHER, "two@example.test, three@example.test"], "teacher_email_invalid"),
                            ([TEACHER, f"{'a' * 250}@example.test"], "teacher_email_invalid"),
                            (["T" * 101, EMAIL], "teacher_invalid"),
                            ([TEACHER, EMAIL, "extra"], "class_columns")):
            with self.subTest(extra=extra):
                self.assertEqual(self.check([*MATH, *extra]).json()["problems"][0]["codes"], [code])

    def test_only_a_file_with_emails_changes_the_teachers(self):
        self.save([*MATH, TEACHER, EMAIL], [*SCIENCE, "Nobody yet", None])
        self.assertEqual(self.listed(), [("Math", TEACHER, EMAIL, False), ("Science", "", "", False)])
        with self.sessions() as session:
            for item in session.scalars(select(ClassInvite)).all():
                self.assertNotIn(EMAIL.encode(), (item.encrypted_teacher_email or b"") + (item.encrypted_teacher_name or b""))
        path = self.child()
        for item in self.as_parent("GET", path).json():
            self.as_parent("POST", f"{path}/{item['class_id']}", {"status": "skipped"})

        # An older file without the teacher columns leaves them.
        self.assertEqual(self.save(MATH, SCIENCE), {"added": 0, "updated": 0, "unchanged": 2, "removed": 0})
        self.assertEqual(self.listed()[0], ("Math", TEACHER, EMAIL, False))
        # An empty cell beside another email removes the teacher. The families' progress stays.
        checked = self.check([*MATH, None, None], [*SCIENCE, TEACHER, EMAIL]).json()
        self.assertEqual((checked["changes"]["updated"], checked["without_teacher"]), (2, 1))
        self.save([*MATH, None, None], [*SCIENCE, TEACHER, EMAIL])
        self.assertEqual(self.listed(), [("Math", "", "", False), ("Science", TEACHER, EMAIL, False)])
        self.assertEqual([item["status"] for item in self.as_parent("GET", path).json()], ["skipped", "skipped"])


class EnrollmentTests(ClassCase):
    def test_a_family_sees_only_its_sections_classes_and_shares_progress(self):
        self.save(SCIENCE, MATH, OTHER_SECTION)
        family = self.families.create(1)
        self.submit(family.token, 1, MAYA)
        path = f"/children/{self.families.children_of(1)[0].id}/classes"
        reply = self.as_parent("GET", path)
        self.assertEqual(reply.headers["cache-control"], "no-store")
        first, second = reply.json()
        self.assertEqual((first["subject"], first["link"], first["code"], first["status"]),
                         ("Science", link("fakesc1"), "fakesc1", None))

        self.assertEqual(self.as_parent("POST", f"{path}/{first['class_id']}", {"status": "joined"}).status_code, 200)
        for status in ("joined", "skipped"):
            self.as_parent("POST", f"{path}/{second['class_id']}", {"status": status})
        self.submit(family.token, 9, MAYA)
        self.assertEqual([item["status"] for item in self.as_parent("GET", path, user=9).json()],
                         ["joined", "skipped"])
        listed = {item["class_id"]: item for item in self.client.get("/admin/classes").json()}
        self.assertEqual((listed[first["class_id"]]["joined"], listed[first["class_id"]]["skipped_families"]), (1, []))
        self.assertEqual(listed[second["class_id"]]["skipped_families"], [family.family_id])

    def test_other_children_classes_and_values_are_refused(self):
        self.save(MATH, OTHER_SECTION)
        path = self.child()
        math, other = self.client.get("/admin/classes").json()
        omar = self.families.find_students(OMAR)[0][0]
        for method, bad, body in (
            ("GET", f"/children/{omar}/classes", None), ("GET", "/children/unknown/classes", None),
            ("POST", f"/children/{omar}/classes/{other['class_id']}", {"status": "joined"}),
            ("POST", f"{path}/{other['class_id']}", {"status": "joined"}), ("POST", f"{path}/999", {"status": "joined"}),
        ):
            self.assertEqual(self.as_parent(method, bad, body).status_code, 404, bad)
        self.assertEqual(self.as_parent("POST", f"{path}/{math['class_id']}", {"status": "done"}).status_code, 422)
        self.assertEqual(self.as_parent("GET", path, user="none").status_code, 401)
        self.client.cookies.set("al_safwa_session", "session-1")
        forged = self.client.post(f"{path}/{math['class_id']}", json={"status": "joined"},
                                  headers={"Origin": "https://evil.test"})
        self.assertEqual(forged.status_code, 403)
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(Enrollment)).all(), [])

        self.families.remove_member(1, 1)
        self.assertEqual(self.as_parent("GET", path).status_code, 404)

    def test_a_corrected_link_is_offered_again_only_to_families_that_skipped(self):
        self.save(MATH, SCIENCE)
        path = self.child()
        for item, status in zip(self.as_parent("GET", path).json(), ("skipped", "joined"), strict=True):
            self.as_parent("POST", f"{path}/{item['class_id']}", {"status": status})
        self.save(row(5, "B", "Math", "fakema2"), row(5, "B", "Science", "fakesc2"))
        self.assertEqual([(item["code"], item["status"]) for item in self.as_parent("GET", path).json()],
                         [("fakema2", None), ("fakesc2", "joined")])

    def test_progress_ends_when_the_child_leaves_and_links_end_with_the_term(self):
        self.save(MATH)
        path = self.child()
        item, = self.as_parent("GET", path).json()
        self.as_parent("POST", f"{path}/{item['class_id']}", {"status": "joined"})
        self.families.remove_child(1, int(path.split("/")[2]))
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(Enrollment)).all(), [])
        self.now = self.now.replace(year=2028)
        retention = Retention(self.sessions, clock=lambda: self.now)
        self.assertEqual(asdict(retention.preview())["class_links"], 1)
        retention.delete(retention.preview())
        self.assertEqual(self.classes.overview(), [])

    def test_saving_stops_when_a_section_left_the_student_list(self):
        checked = self.classes.check([(1, HEADINGS), (2, OTHER_SECTION)]).classes
        expected = self.classes.preview(checked)
        self.load([item for item in STUDENTS if item.name != OMAR])
        with self.assertRaises(StudentListError):
            self.classes.replace(checked, expected)


class FatherTests(AdminCase):
    def fathers(self, text):
        return self.post("/fathers/find", {"name": text}).json()

    def test_siblings_are_grouped_and_linked_when_the_family_is_created(self):
        siblings, = self.fathers("sami adam")
        self.assertEqual((siblings["father"], siblings["similar"]), ("Sami Adam Fakename", False))
        self.assertEqual([child["name"] for child in siblings["children"]], [LINA, OMAR])
        ids = [child["student_id"] for child in siblings["children"]]

        created = self.post("/families", {"seats": 2, "label": siblings["father"], "student_ids": ids}).json()
        info, = self.client.get("/admin/families").json()
        self.assertEqual((info["seats"], {child["name"] for child in info["children"]}), (2, {OMAR, LINA}))
        self.assertEqual({child["family_id"] for child in self.fathers("sami adam")[0]["children"]}, {1})

        # The link still asks for a child's full name and never shows the names first.
        token = created["link"].split("#invite=")[1]
        before = self.families.invitation(token, 1)
        self.assertEqual((before.status, before.children), ("known_child", []))
        self.assertEqual(self.submit(token, 1, OTHER).status, "not_matched")
        self.assertEqual(set(self.submit(token, 1, LINA).children), {OMAR, LINA})

        again = self.post("/families", {"seats": 2, "student_ids": ids})
        self.assertEqual(again.json()["detail"], {"code": "student_taken"})
        for body, code in (({"seats": 1, "student_ids": ids}, "seats_full"),
                           ({"seats": 1, "student_ids": [999]}, "no_student")):
            self.assertEqual(self.post("/families", body).json()["detail"], {"code": code})
        self.assertEqual(len(self.client.get("/admin/families").json()), 1)

    def test_the_fathers_own_name_comes_first_and_close_names_are_marked(self):
        self.load([*STUDENTS, STUDENTS[0].__class__("2", "A", "Zain Sami Adam Different"),
                   STUDENTS[0].__class__("2", "A", "Hala Fadi Sami Fakename")])
        found = self.fathers("sami")
        self.assertEqual([(item["father"], item["similar"]) for item in found], [
            ("Sami Adam Different", True), ("Sami Adam Fakename", True), ("Sami Sami Fakename", False),
            ("Fadi Sami Fakename", False),
        ])
        self.assertEqual(self.fathers("lina"), [])
        self.assertEqual(self.fathers("s"), [])
