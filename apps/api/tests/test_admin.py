import hashlib
from datetime import timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select

from app.auth import Auth
from app.main import create_app
from app.models import AppUser, AuditEvent, UserSession
from app.student_list import MAX_FILE_BYTES
from test_families import LINA, MAYA, MAYA_VARIANT, OMAR, OTHER, SHARED, STUDENTS, FamilyCase

ORIGIN = {"Origin": "http://localhost:8000"}


def workbook(*rows, headings=("Name", "Grade", "Section")):
    book, output = Workbook(), BytesIO()
    for row in (headings, *rows):
        book.active.append(row)
    book.save(output)
    return output.getvalue()


class AdminCase(FamilyCase):
    def setUp(self):
        super().setUp()
        auth = Auth("fake-client", None, self.cipher, self.sessions, clock=lambda: self.now)
        self.app = create_app(auth=auth, families=self.families)
        self.client = self.enterContext(TestClient(self.app, base_url="https://testserver"))
        with self.sessions.begin() as session:
            session.get(AppUser, 9).role = "admin"
            session.add_all(
                UserSession(
                    token_hash=hashlib.sha256(f"session-{user_id}".encode()).hexdigest(), user_id=user_id,
                    client="web", signed_in_at=self.now, expires_at=self.now + timedelta(hours=12),
                )
                for user_id in (1, 9)
            )
        self.client.cookies.set("al_safwa_session", "session-9")

    def post(self, path, body=None, **options):
        return self.client.post(f"/admin{path}", json=body, headers=ORIGIN, **options)

    def upload(self, path, content, **params):
        return self.client.post(f"/admin/students/{path}", content=content, headers=ORIGIN, params=params)


class AdminRouteTests(AdminCase):
    def test_every_route_needs_the_administrator_and_the_assistants_origin(self):
        paths = [
            ("GET", "/term"), ("POST", "/term"), ("POST", "/holidays"), ("POST", "/holidays/1/remove"),
            ("POST", "/students/check"), ("POST", "/students/import"),
            ("POST", "/students/find"), ("GET", "/families"), ("POST", "/families"),
            ("POST", "/families/carry-over"), ("POST", "/families/1/link"), ("POST", "/families/1/unlock"),
            ("POST", "/families/1/seats"), ("POST", "/families/1/children"),
            ("POST", "/families/1/children/1/remove"), ("POST", "/families/1/members/1/remove"),
            ("POST", "/fathers/find"), ("GET", "/classes"), ("GET", "/last-read"), ("GET", "/archive"),
            ("GET", "/archive/1/2027-02-28"), ("POST", "/classes/check"),
            ("POST", "/classes/import"), ("POST", "/accounts/find"), ("POST", "/accounts/1/delete"),
            ("POST", "/conversations/find"), ("POST", "/conversations/1/open"),
        ]
        for method, path in paths:
            with self.subTest(path=path, method=method):
                url = f"/admin{path}"
                self.client.cookies.set("al_safwa_session", "session-1")
                self.assertEqual(self.client.request(method, url, headers=ORIGIN).status_code, 403)
                self.client.cookies.set("al_safwa_session", "unknown")
                self.assertEqual(self.client.request(method, url, headers=ORIGIN).status_code, 401)
                if method == "POST":
                    self.client.cookies.set("al_safwa_session", "session-9")
                    self.assertEqual(
                        self.client.request(method, url, headers={"Origin": "https://evil.test"}).status_code, 403)

    def test_term_and_list_import_with_confirmation(self):
        before = self.client.get("/admin/term")
        self.assertEqual(before.headers["cache-control"], "no-store")
        self.assertEqual(sum(item["students"] for item in before.json()["sections"]), len(STUDENTS))

        content = workbook([MAYA, 6, "B"], [LINA, 1, "A"])
        checked = self.upload("check", content).json()
        self.assertEqual(checked["problems"], [])
        self.assertEqual(checked["changes"], {
            "added": 0, "moved": 1, "unchanged": 1, "removed": 4, "removed_from_families": 0,
        })
        stale = self.upload("import", content, **{**checked["changes"], "added": 5})
        self.assertEqual((stale.status_code, stale.json()["detail"]), (409, {"code": "list_changed"}))
        self.assertEqual(self.client.get("/admin/term").json(), before.json())

        saved = self.upload("import", content, **checked["changes"])
        self.assertEqual(saved.json()["sections"], [
            {"grade": "1", "section": "A", "students": 1}, {"grade": "6", "section": "B", "students": 1},
        ])
        with self.sessions() as session:
            event = session.scalars(select(AuditEvent).where(AuditEvent.action == "import_students")
                                    .order_by(AuditEvent.id.desc())).first()
        self.assertEqual((event.actor_user_id, event.details), (9, checked["changes"]))

        renewed = self.post("/term", {"name": "Next", "starts_on": "2027-09-01", "ends_on": "2028-01-15"})
        self.assertEqual((renewed.json()["name"], renewed.json()["sections"]), ("Next", []))
        wrong = self.post("/term", {"name": "Bad", "starts_on": "2027-09-01", "ends_on": "2027-01-15"})
        self.assertEqual(wrong.json()["detail"], {"code": "term_dates"})

    def test_holidays_are_added_to_the_term_and_removed(self):
        feast = {"name": "Fake feast", "starts_on": "2027-03-09", "ends_on": "2027-03-11"}
        whole_term = {"name": "Fake day", "starts_on": "2027-01-31", "ends_on": "2027-06-15"}

        def listed():
            return self.client.get("/admin/term").json()["holidays"]

        self.assertEqual(listed(), [])
        for body in ({**feast, "name": "  Fake   feast "}, whole_term):
            reply = self.post("/holidays", body)
            self.assertEqual((reply.json(), reply.headers["cache-control"]), ({"done": True}, "no-store"))
        self.assertEqual(listed(), [{"holiday_id": 2, **whole_term}, {"holiday_id": 1, **feast}])
        for wrong, code in (
            ({"name": "  "}, "holiday_name"), ({"ends_on": "2027-03-08"}, "holiday_dates"),
            ({"starts_on": "2026-03-09"}, "holiday_outside_term"), ({"ends_on": "2028-03-11"}, "holiday_outside_term"),
        ):
            reply = self.post("/holidays", {**feast, **wrong})
            self.assertEqual((reply.status_code, reply.json()["detail"]), (409, {"code": code}))
        self.assertEqual(self.post("/holidays", {**feast, "name": "x" * 51}).status_code, 422)

        self.assertEqual(self.post("/holidays/2/remove").json(), {"done": True})
        self.assertEqual(self.post("/holidays/2/remove").json()["detail"], {"code": "no_holiday"})
        self.assertEqual(listed(), [{"holiday_id": 1, **feast}])
        with self.sessions() as session:
            events = session.scalars(select(AuditEvent).where(AuditEvent.action.like("%holiday"))
                                     .order_by(AuditEvent.id)).all()
        first, second = ({"holiday_id": number, "starts_on": body["starts_on"], "ends_on": body["ends_on"]}
                         for number, body in ((1, feast), (2, whole_term)))
        self.assertEqual([(event.action, event.actor_user_id, event.details) for event in events], [
            ("add_holiday", 9, first), ("add_holiday", 9, second), ("remove_holiday", 9, second)])
        self.post("/term", {"name": "Next", "starts_on": "2027-09-01", "ends_on": "2028-01-15"})
        self.assertEqual(listed(), [])

    def test_a_bad_file_reports_rows_without_names_and_cannot_be_imported(self):
        content = workbook(["Maya Fakename", 5, "B"], [LINA, 99, "A"], [OMAR, 5, "A"], [OMAR, 5, "a"])
        checked = self.upload("check", content)
        self.assertEqual(checked.json()["problems"], [
            {"row": 2, "codes": ["name_short"], "same_as_row": None},
            {"row": 3, "codes": ["grade_invalid"], "same_as_row": None},
            {"row": 5, "codes": ["duplicate"], "same_as_row": 4},
        ])
        self.assertIsNone(checked.json()["changes"])
        self.assertNotIn("Fakename", checked.text)
        zeros = dict(added=0, moved=0, unchanged=0, removed=0, removed_from_families=0)
        self.assertEqual(self.upload("import", content, **zeros).status_code, 409)
        for bad, code in ((b"not excel", "file_unreadable"), (b"", "file_unreadable"),
                          (b"x" * (MAX_FILE_BYTES + 1), "file_too_large")):
            self.assertEqual(self.upload("check", bad).json()["detail"], {"code": code})

    def test_family_management(self):
        created = self.post("/families", {"seats": 2, "label": "Fake family"}).json()
        family, token = f"/families/{created['family_id']}", created["link"].split("#invite=")[1]
        self.submit(token, 1, MAYA)
        for _ in range(3):
            self.submit(token, 2, OTHER)
        listed = self.client.get("/admin/families")
        info, = listed.json()
        self.assertEqual((info["label"], info["seats"], info["account_limit"], info["locked"]),
                         ("Fake family", 2, 4, True))
        self.assertEqual([(child["name"], child["grade"]) for child in info["children"]], [(MAYA, "5")])
        self.assertEqual(info["members"], [{"user_id": 1, "email": "u***@example.test"}])
        self.assertNotIn(token, listed.text)

        self.assertEqual(self.post(f"{family}/unlock").json(), {"done": True})
        found = self.post("/students/find", {"name": SHARED}).json()
        self.assertEqual(len(found), 2)
        self.assertEqual(self.post(f"{family}/children", {"student_id": found[0]["student_id"]}).status_code, 200)
        self.assertEqual(self.post(f"{family}/seats", {"seats": 1}).json()["detail"], {"code": "seats_in_use"})
        self.assertEqual(self.post(f"{family}/seats", {"seats": 21}).status_code, 422)
        self.assertEqual(self.post(f"{family}/children/{found[0]['student_id']}/remove").status_code, 200)
        self.assertEqual(self.post(f"{family}/seats", {"seats": 1}).status_code, 200)

        replaced = self.post(f"{family}/link").json()["link"]
        self.assertEqual(self.families.invitation(token, 1).status, "invalid")
        self.assertEqual(self.families.invitation(replaced.split("#invite=")[1], 1).status, "member")
        self.assertEqual(self.post(f"{family}/members/1/remove").status_code, 200)
        self.assertEqual(self.client.get("/children", headers={"Authorization": "Bearer session-1"}).json(), [])
        self.assertEqual(self.post("/families/999/unlock").json()["detail"], {"code": "no_family"})
        self.assertEqual(self.post("/families/carry-over").json(),
                         {"families": 0, "children": 0, "families_to_review": []})
        with self.sessions() as session:
            actors = {event.actor_user_id for event in session.scalars(
                select(AuditEvent).where(AuditEvent.action.in_(["create_family", "unlock_family", "remove_child"])))}
        self.assertEqual(actors, {9})

    def test_student_search_accepts_part_of_a_name_and_spelling_variants(self):
        family = self.families.create(1)
        self.submit(family.token, 1, MAYA)

        def names(text):
            return [item["name"] for item in self.post("/students/find", {"name": text}).json()]

        first, father = MAYA_VARIANT.split()[:2]
        for text in (MAYA_VARIANT, first, f"{father} {first}"):
            self.assertEqual(names(text), [MAYA])
        self.assertEqual(names("sami adam"), [LINA, OMAR])
        self.assertEqual(names("lina omar"), [])
        for short in ("a", " . ", "-"):
            self.assertEqual(names(short), [])
        taken, = self.post("/students/find", {"name": first}).json()
        free, = self.post("/students/find", {"name": "omar"}).json()
        self.assertEqual((taken["family_id"], free["family_id"]), (family.family_id, None))

    def test_deleting_an_account_ends_its_access_and_keeps_the_family(self):
        token = self.families.create(1).token
        self.submit(token, 1, MAYA)
        self.submit(token, 2, MAYA)
        found = self.post("/accounts/find", {"email": " USER1@example.test "})
        self.assertEqual(found.json(), [
            {"user_id": 1, "role": "parent", "status": "active", "last_sign_in_at": None, "family_ids": [1]}])
        self.assertEqual(self.post("/accounts/find", {"email": "user@example.test"}).json(), [])

        parent = {"Authorization": "Bearer session-1"}
        self.assertEqual(len(self.client.get("/children", headers=parent).json()), 1)
        self.assertEqual(self.post("/accounts/1/delete").json(), {"done": True})
        self.assertEqual(self.client.get("/children", headers=parent).status_code, 401)
        self.assertEqual((self.members(), self.child_count()), ([(1, 2)], 1))
        self.assertEqual(self.post("/accounts/find", {"email": "user1@example.test"}).json(), [])
        self.assertEqual(self.post("/accounts/1/delete").json()["detail"], {"code": "no_account"})
        self.assertEqual(self.post("/accounts/9/delete").json()["detail"], {"code": "own_account"})
        with self.sessions() as session:
            event = session.scalar(select(AuditEvent).where(AuditEvent.action == "delete_user"))
        self.assertEqual((event.actor_user_id, event.details), (9, {"user_id": 1}))
