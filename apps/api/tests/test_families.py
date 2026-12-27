import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth import Auth
from app.crypto import TokenCipher
from app.families import Families, FamilyError, main
from app.homework import HomeworkAnswers
from app.main import create_app
from app.models import AppUser, AuditEvent, Family, FamilyChild, FamilyMember, UserSession
from app.names import NameIndex
from app.student_list import ListedStudent, StudentLists
from db_support import MigratedDatabaseCase
from test_names import arabic

MAYA, MAYA_VARIANT = arabic("mayT AHmd ebd allh"), arabic("mayh aHmd ebdallh")
OMAR = "Omar Sami Adam Fakename"
LINA = "Lina Sami Adam Fakename"
OTHER = "Noor Tariq Zaid Otherfake"
SHARED = "Sami Sami Sami Fakename"
STUDENTS = [ListedStudent("5", "B", MAYA), ListedStudent("7", "A", OMAR), ListedStudent("1", "A", LINA),
            ListedStudent("5", "B", OTHER), ListedStudent("5", "A", SHARED), ListedStudent("5", "B", SHARED)]


class FamilyCase(MigratedDatabaseCase):
    def setUp(self):
        super().setUp()
        self.now = datetime(2027, 3, 1, 9, tzinfo=UTC)
        self.cipher, names = TokenCipher(Fernet.generate_key()), NameIndex(b"k" * 32)
        self.lists = StudentLists(self.cipher, names, self.sessions)
        self.lists.set_term("Fake term", date(2027, 1, 31), date(2027, 6, 15))
        self.load(STUDENTS)
        self.families = Families(self.cipher, names, self.sessions, clock=lambda: self.now)
        with self.sessions.begin() as session:
            session.add_all(
                AppUser(id=number, google_subject=f"fake-{number}", role="parent", status="active",
                        encrypted_email=self.cipher.encrypt(f"user{number}@example.test"))
                for number in range(1, 10)
            )

    def load(self, students):
        self.lists.replace(students, self.lists.preview(students))

    def submit(self, token, user_id, name):
        return self.families.submit_name(token, user_id, name)

    def members(self):
        with self.sessions() as session:
            return sorted(tuple(row) for row in session.execute(select(FamilyMember.family_id, FamilyMember.user_id)))

    def child_count(self):
        with self.sessions() as session:
            return len(session.scalars(select(FamilyChild)).all())


class JoinTests(FamilyCase):
    def test_the_first_member_confirms_children_up_to_the_seats(self):
        token = self.families.create(2).token
        self.assertEqual(self.families.invitation(token, 1).status, "first_child")
        joined = self.submit(token, 1, MAYA_VARIANT)
        self.assertEqual((joined.status, joined.children, joined.seats_left), ("member", [MAYA], 1))
        self.assertEqual(self.submit(token, 1, OMAR).children, [MAYA, OMAR])
        self.assertEqual(self.submit(token, 1, OMAR).status, "member")
        self.assertEqual(self.submit(token, 1, LINA).status, "seats_full")
        self.assertEqual(self.child_count(), 2)

        family_id = self.members()[0][0]
        self.families.set_seats(family_id, 3)
        self.assertEqual(self.submit(token, 1, LINA).children, [MAYA, OMAR, LINA])

    def test_another_member_needs_a_child_already_confirmed(self):
        token = self.families.create(2).token
        self.submit(token, 1, MAYA)
        before = self.families.invitation(token, 2)
        self.assertEqual((before.status, before.children), ("known_child", []))
        refused = self.submit(token, 2, OMAR)
        self.assertEqual((refused.status, refused.children, refused.attempts_left), ("not_matched", [], 2))
        joined = self.submit(token, 2, MAYA)
        self.assertEqual((joined.status, joined.children), ("member", [MAYA]))
        self.assertEqual(self.members(), [(1, 1), (1, 2)])

    def test_accounts_stop_at_seats_plus_two(self):
        token = self.families.create(1).token
        for user_id in (1, 2, 3):
            self.assertEqual(self.submit(token, user_id, MAYA).status, "member")
        self.assertEqual(self.submit(token, 4, MAYA).status, "accounts_full")
        self.assertEqual(self.families.invitation(token, 4).status, "accounts_full")
        self.assertEqual(len(self.members()), 3)

    def test_unknown_shared_and_taken_names_get_the_same_reply(self):
        self.submit(self.families.create(1).token, 9, OTHER)
        replies = []
        for name in ("Nobody Has This Name", SHARED, OTHER, "Omar Sami Adam"):
            replies.append(self.submit(self.families.create(1).token, 1, name))
        self.assertEqual(len({repr(reply) + str(reply.children) for reply in replies}), 1)
        self.assertEqual(replies[0].status, "not_matched")

    def test_three_wrong_names_lock_new_accounts_and_children_only(self):
        link = self.families.create(2)
        self.submit(link.token, 1, MAYA)
        self.assertEqual(self.submit(link.token, 2, OTHER).attempts_left, 2)
        # Repeating a confirmed child must not clear the count, or a member could guess forever.
        self.submit(link.token, 1, MAYA)
        self.assertEqual(self.submit(link.token, 1, "Nobody Has This Name").attempts_left, 1)
        self.assertEqual(self.submit(link.token, 3, OTHER).status, "locked")

        self.assertEqual(self.submit(link.token, 2, MAYA).status, "locked")
        self.assertEqual(self.submit(link.token, 1, OMAR).status, "locked")
        kept = self.families.invitation(link.token, 1)
        self.assertEqual((kept.status, kept.children), ("member", [MAYA]))
        self.families.unlock(link.family_id)
        self.assertEqual(self.submit(link.token, 2, MAYA).status, "member")

    def test_replaced_unknown_and_ended_links_look_the_same(self):
        link = self.families.create(1)
        self.submit(link.token, 1, MAYA)
        replacement = self.families.replace_link(link.family_id)
        self.assertEqual(self.families.invitation(link.token, 1), self.families.invitation("unknown", 1))
        self.assertEqual(self.families.invitation(replacement.token, 1).status, "member")

        self.now = datetime(2027, 6, 15, 20, 59, tzinfo=UTC)  # 23:59 in Amman on the last day.
        self.assertEqual(self.submit(replacement.token, 2, MAYA).status, "member")
        self.now = datetime(2027, 6, 15, 21, 0, tzinfo=UTC)
        self.assertEqual(self.submit(replacement.token, 3, MAYA).status, "invalid")
        self.assertEqual(self.families.invitation(replacement.token, 1).status, "invalid")
        with self.assertRaises(FamilyError):
            self.families.create(1)

    def test_simultaneous_requests_cannot_pass_the_limits(self):
        token = self.families.create(1).token
        with ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(lambda user_id: self.submit(token, user_id, MAYA).status, range(1, 9)))
        self.assertEqual(sorted(replies), ["accounts_full"] * 5 + ["member"] * 3)

        tokens = [self.families.create(1).token for _ in range(4)]
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda pair: self.submit(pair[1], pair[0], OMAR).status, enumerate(tokens, 1)))
        self.assertEqual(sorted(replies), ["member"] + ["not_matched"] * 3)


class AdministrationTests(FamilyCase):
    def run_command(self, *argv):
        output = io.StringIO()
        return main([str(value) for value in argv], output, self.families), output.getvalue()

    def test_create_prints_the_link_and_stores_only_its_hash(self):
        code, output = self.run_command("create", 2, "--label", "Fake family")
        self.assertEqual(code, 0)
        token = output.strip().split("http://localhost:8000/#invite=")[1]
        self.assertEqual(self.submit(token, 1, MAYA).status, "member")
        with self.sessions() as session:
            family = session.scalars(select(Family)).one()
            events = json.dumps([event.details for event in session.scalars(select(AuditEvent))])
        self.assertNotIn(token, family.link_hash)
        self.assertNotIn(b"Fake family", family.encrypted_label)
        for private in (token, MAYA, "Fake family", "example.test"):
            self.assertNotIn(private, events)
        _, listing = self.run_command("list")
        self.assertIn("Fake family  children 1/2  accounts 1/4  open  [1:u***@example.test]", listing)
        self.assertNotIn(token, listing)

    def test_the_administrator_links_a_shared_name(self):
        link = self.families.create(1)
        _, output = self.run_command("find-student", SHARED)
        self.assertIn("grade 5, section A", output)
        self.assertIn("grade 5, section B", output)
        student_id = self.families.find_students(SHARED)[1][0]
        self.assertEqual(self.run_command("link-child", link.family_id, student_id)[0], 0)
        self.assertEqual(self.submit(link.token, 1, SHARED).status, "member")
        other = self.families.create(1)
        self.assertIn("already in a family", self.run_command("link-child", other.family_id, student_id)[1])
        self.assertIn("no free seat", self.run_command(
            "link-child", link.family_id, self.families.find_students(OMAR)[0][0])[1])

    def test_removing_a_member_and_refusing_unsafe_seats(self):
        link = self.families.create(2)
        for name in (MAYA, OMAR):
            self.submit(link.token, 1, name)
        self.submit(link.token, 2, MAYA)
        self.assertEqual(self.run_command("seats", link.family_id, 1)[0], 1)
        self.assertEqual(self.run_command("remove-member", link.family_id, 2)[0], 0)
        self.assertEqual(self.members(), [(link.family_id, 1)])
        self.assertEqual(self.run_command("remove-member", link.family_id, 2)[0], 1)
        self.assertEqual(self.run_command("unlock", 999)[0], 1)

    def test_families_move_to_the_next_term_by_exact_name(self):
        link = self.families.create(2)
        for name in (MAYA, OMAR):
            self.submit(link.token, 1, name)
        gone = self.families.create(1)
        self.submit(gone.token, 2, OTHER)

        self.lists.set_term("Next term", date(2027, 9, 1), date(2028, 1, 15))
        self.load([ListedStudent("6", "C", MAYA_VARIANT), ListedStudent("8", "A", LINA)])
        self.assertEqual(self.families.invitation(link.token, 1).status, "invalid")
        result = self.families.carry_over()
        self.assertEqual((result.families, result.children), (1, 1))
        self.assertEqual(result.families_to_review, [link.family_id, gone.family_id])

        renewed = self.families.invitation(link.token, 1)
        self.assertEqual((renewed.status, renewed.children, renewed.seats_left), ("member", [MAYA_VARIANT], 1))
        self.assertEqual(self.families.find_students(MAYA)[0][1:], ("6", "C"))
        self.assertEqual(self.families.invitation(gone.token, 2).status, "invalid")


class RouteTests(FamilyCase):
    def setUp(self):
        super().setUp()
        self.auth = Auth("fake-client", None, self.cipher, self.sessions, clock=lambda: self.now)
        # These synthetic grants must have no effect: the family records decide.
        ignored = {"1": {"999": "999"}}
        app = create_app(
            auth=self.auth, families=self.families,
            homework=HomeworkAnswers(ignored, lambda *args: []),
            lessons=HomeworkAnswers(ignored, lambda *args: [], topic="lessons"),
        )
        self.client = self.enterContext(TestClient(app, base_url="https://testserver"))
        with self.sessions.begin() as session:
            session.add_all(
                UserSession(
                    token_hash=hashlib.sha256(token.encode()).hexdigest(), user_id=user_id, client="web",
                    signed_in_at=self.now, expires_at=self.now + timedelta(days=120),
                )
                for user_id, token in enumerate(("fake-session", "session-2", "session-3"), 1)
            )

    def get(self, path, user_id=1):
        token = "fake-session" if user_id == 1 else f"session-{user_id}"
        return self.client.get(path, headers={"Authorization": f"Bearer {token}"})

    def test_the_family_shares_its_children_and_no_other_family_reaches_them(self):
        link = self.families.create(2)
        for name in (MAYA, OMAR):
            self.submit(link.token, 1, name)
        self.submit(link.token, 2, MAYA)
        self.submit(self.families.create(1).token, 3, OTHER)

        children = self.get("/children").json()
        self.assertEqual([child["name"] for child in children], [MAYA, OMAR])
        self.assertEqual(self.get("/children", 2).json(), children)
        self.assertEqual([child["name"] for child in self.get("/children", 3).json()], [OTHER])
        for child in children:
            for topic in ("homework", "lessons"):
                path = f"/children/{child['child_id']}/{topic}"
                self.assertEqual([self.get(path, user).status_code for user in (1, 2, 3)], [200, 200, 404])
        self.assertEqual(self.get("/children/999/homework").status_code, 404)

    def test_removal_and_the_end_of_the_term_stop_access_on_the_next_request(self):
        link = self.families.create(1)
        for user_id in (1, 2):
            self.submit(link.token, user_id, MAYA)
        path = f"/children/{self.get('/children').json()[0]['child_id']}/homework"
        self.families.remove_member(link.family_id, 2)
        self.assertEqual((self.get("/children", 2).json(), self.get(path, 2).status_code), ([], 404))

        # A lock stops new names only.
        for _ in range(3):
            self.submit(link.token, 1, "Nobody Has This Name")
        self.submit(link.token, 3, OTHER)
        self.assertEqual(self.get(path).status_code, 200)
        self.now = datetime(2027, 6, 15, 21, 0, tzinfo=UTC)
        self.assertEqual((self.get("/children").json(), self.get(path).status_code), ([], 404))

    def test_a_student_dropped_from_the_list_disappears(self):
        self.submit(self.families.create(1).token, 1, MAYA)
        self.load([student for student in STUDENTS if student.name != MAYA])
        self.assertEqual(self.get("/children").json(), [])

    def test_routes_need_a_session_and_the_assistants_origin(self):
        token = self.families.create(1).token
        body = {"invite": token, "name": MAYA}
        self.assertEqual(self.client.post("/family/invitation", json=body).status_code, 401)
        self.assertEqual(self.client.post("/family/name", json=body).status_code, 401)

        self.client.cookies.set("al_safwa_session", "fake-session")
        self.assertEqual(
            self.client.post("/family/name", json=body, headers={"Origin": "https://evil.test"}).status_code, 403)
        self.assertEqual(self.members(), [])
        origin = {"Origin": "http://localhost:8000"}
        reply = self.client.post("/family/name", json=body, headers=origin)
        self.assertEqual(reply.json(), {"status": "member", "children": [MAYA], "seats_left": 0, "attempts_left": None})
        self.assertEqual(reply.headers["cache-control"], "no-store")
        reply = self.client.post("/family/invitation", json={"invite": token}, headers=origin)
        self.assertEqual(reply.json()["status"], "member")
