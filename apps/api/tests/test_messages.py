import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text

from app.messages import (
    FAMILY_HOURLY_LIMIT, MAX_FOUND_CONVERSATIONS, MAX_MESSAGE_LENGTH, MAX_PREVIEW_LENGTH, MAX_SHOWN_MESSAGES,
    Messages,
)
from app.models import AppUser, AuditEvent, Conversation, Message, UserSession
from app.retention import Retention
from app.student_list import ListedStudent
from test_admin import ORIGIN
from test_classes import ClassCase, row
from test_families import MAYA, OMAR, OTHER, STUDENTS

FATHER, MOTHER, STRANGER, OMARS_PARENT, MATH_TEACHER, SCIENCE_TEACHER, NEW_TEACHER, ADMIN = 1, 2, 3, 4, 5, 6, 7, 9


def email(user):
    return f"user{user}@example.test"


def taught(grade, section, subject, code, teacher, name="Mr Fake"):
    return [*row(grade, section, subject, code), name, email(teacher) if teacher else None]


MATH = taught(5, "B", "Math", "fakema1", MATH_TEACHER, "Mr Math")
SCIENCE = taught(5, "B", "Science", "fakesc1", SCIENCE_TEACHER, "Ms Science")
OMARS_MATH = taught(7, "A", "Math", "fakema7", MATH_TEACHER, "Mr Math")


class MessageCase(ClassCase):
    """Two parents of Maya in 5 B, a stranger with another child there, and Omar's parent in 7 A."""

    def setUp(self):
        super().setUp()
        with self.sessions.begin() as session:
            for user in range(1, 9):
                session.get(AppUser, user).encrypted_name = self.cipher.encrypt(f"Google {user}")
            session.query(UserSession).delete()
            session.add_all(
                UserSession(
                    token_hash=hashlib.sha256(f"session-{user}".encode()).hexdigest(), user_id=user, client="web",
                    signed_in_at=self.now, expires_at=self.now + timedelta(days=120))
                for user in range(1, 10)
            )
        self.save(MATH, SCIENCE, OMARS_MATH)
        self.family = self.families.create(2)
        for user in (FATHER, MOTHER):
            self.submit(self.family.token, user, MAYA)
        self.submit(self.families.create(1).token, STRANGER, OTHER)
        self.submit(self.families.create(1).token, OMARS_PARENT, OMAR)
        self.maya, = (child.id for child in self.families.children_of(FATHER))
        self.math, self.science, self.omars_math = (
            item["class_id"] for item in self.client.get("/admin/classes").json())
        self.to_math = f"/children/{self.maya}/teachers/{self.math}/messages"
        self.messages = Messages(self.families)

    def sign_in_everyone(self):
        with self.sessions.begin() as session:
            session.query(UserSession).update({"signed_in_at": self.now, "expires_at": self.now + timedelta(hours=12)})

    def call(self, user, method, path, body=None):
        return self.as_parent(method, path, body, user)

    def write(self, user, path, content):
        reply = self.call(user, "POST", path, {"text": content})
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def status(self, user):
        return self.call(user, "GET", "/messages/status").json()

    def inbox(self, user):
        return self.call(user, "GET", "/teacher/conversations").json()

    def start(self, content="A question", teacher=MATH_TEACHER, path=None):
        """The teacher has opened the app and the father has written. Returns the teacher's path."""
        self.status(teacher)
        self.write(FATHER, path or self.to_math, content)
        return f"/teacher/conversations/{self.inbox(teacher)[0]['conversation_id']}"


class ConversationTests(MessageCase):
    def test_a_family_and_a_teacher_talk_and_see_what_is_new(self):
        listed = self.call(FATHER, "GET", f"/children/{self.maya}/teachers")
        self.assertEqual(listed.headers["cache-control"], "no-store")
        self.assertEqual([(item["subject"], item["teacher"], item["active"], item["started"]) for item in listed.json()],
                         [("Math", "Mr Math", False, False), ("Science", "Ms Science", False, False)])
        # A subject without a teacher in the file is left out.
        self.save(MATH, SCIENCE, OMARS_MATH, taught(5, "B", "Art", "fakeart", None, None))
        self.assertEqual(self.call(FATHER, "GET", f"/children/{self.maya}/teachers").json(), listed.json())
        # Until the teacher opens the app, a message would reach nobody.
        early = self.call(FATHER, "POST", self.to_math, {"text": "Hello"})
        self.assertEqual((early.status_code, early.json()["detail"]), (409, {"code": "teacher_inactive"}))
        self.assertEqual(self.status(FATHER), {"teaches": False, "unread_as_teacher": 0, "unread_by_child": {}})
        self.assertEqual(self.status(MATH_TEACHER), {"teaches": True, "unread_as_teacher": 0, "unread_by_child": {}})
        self.assertEqual(self.inbox(MATH_TEACHER), [])

        sent = self.write(FATHER, self.to_math, "  Maya was ill.\nWhat did she miss?  ")
        self.assertEqual((sent["subject"], sent["teacher"], sent["can_write"], sent["older_hidden"]),
                         ("Math", "Mr Math", True, False))
        self.assertEqual([(item["text"], item["mine"], item["sender"]) for item in sent["messages"]],
                         [("Maya was ill.\nWhat did she miss?", True, "Google 1")])
        seen = self.call(MOTHER, "GET", self.to_math).json()["messages"]
        self.assertEqual([(item["mine"], item["sender"]) for item in seen], [(False, "Google 1")])

        self.assertEqual(self.status(MATH_TEACHER)["unread_as_teacher"], 1)
        item, = self.inbox(MATH_TEACHER)
        self.assertEqual((item["student"], item["grade"], item["section"], item["subject"], item["unread"]),
                         (MAYA, "5", "B", "Math", 1))
        self.assertTrue(item["last_text"].startswith("Maya was ill."))
        path = f"/teacher/conversations/{item['conversation_id']}"
        self.assertEqual(self.call(MATH_TEACHER, "GET", path).json()["student"], MAYA)
        self.assertEqual((self.status(MATH_TEACHER)["unread_as_teacher"], self.inbox(MATH_TEACHER)[0]["unread"]), (0, 0))
        answered = self.write(MATH_TEACHER, path, "Page 45.")["messages"]
        self.assertEqual([(item["from_teacher"], item["mine"]) for item in answered], [(False, False), (True, True)])

        # Each account of the family has its own mark, and opening the conversation clears only that one.
        for user in (FATHER, MOTHER):
            self.assertEqual(self.status(user)["unread_by_child"], {str(self.maya): 1})
        read = self.call(FATHER, "GET", self.to_math).json()["messages"]
        self.assertEqual((read[-1]["text"], read[-1]["sender"]), ("Page 45.", "Mr Math"))
        self.assertEqual((self.status(FATHER)["unread_by_child"], self.status(MOTHER)["unread_by_child"]),
                         ({}, {str(self.maya): 1}))
        self.write(FATHER, self.to_math, "Thank you")  # Only the teacher's messages are new to the mother.
        self.assertEqual(self.status(MOTHER)["unread_by_child"], {str(self.maya): 1})
        math, science = self.call(MOTHER, "GET", f"/children/{self.maya}/teachers").json()
        self.assertEqual((math["active"], math["started"], math["unread"]), (True, True, 1))
        self.assertEqual((science["active"], science["started"], science["unread"]), (False, False, 0))

    def test_nobody_else_can_read_or_write(self):
        path = self.start()
        self.status(SCIENCE_TEACHER)
        child, omars = f"/children/{self.maya}/teachers", f"/children/{self.maya}/teachers/{self.omars_math}/messages"
        cases = [
            # Another family of the same section, the family of another section, and both teachers as if they were family.
            *((user, "GET", target) for user in (STRANGER, OMARS_PARENT, MATH_TEACHER, SCIENCE_TEACHER, ADMIN)
              for target in (child, self.to_math)),
            # Another teacher of the same section, and families as if they were the teacher.
            *((user, "GET", path) for user in (SCIENCE_TEACHER, NEW_TEACHER, FATHER, STRANGER, ADMIN)),
            (FATHER, "GET", omars), (FATHER, "GET", f"{child}/999/messages"), (MATH_TEACHER, "GET", f"{path}99"),
        ]
        for user, method, target in cases:
            with self.subTest(user=user, target=target):
                self.assertEqual(self.call(user, method, target).status_code, 404)
                if target != child:
                    self.assertEqual(self.call(user, "POST", target, {"text": "Hi"}).status_code, 404)
        for user in (FATHER, STRANGER, SCIENCE_TEACHER, ADMIN):
            self.assertEqual(self.inbox(user), [])
        for user in (STRANGER, OMARS_PARENT, SCIENCE_TEACHER):
            status = self.status(user)
            self.assertEqual((status["unread_as_teacher"], status["unread_by_child"]), (0, {}))
        with self.sessions() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Message)), 1)

        for target in (child, self.to_math, path, "/teacher/conversations", "/messages/status"):
            self.assertEqual(self.call("none", "GET", target).status_code, 401, target)
        self.assertEqual(self.call(FATHER, "GET", f"/children/{2**31}/teachers").status_code, 422)
        self.client.cookies.set("al_safwa_session", f"session-{FATHER}")
        for origin, expected in (("https://evil.test", 403), (ORIGIN["Origin"], 200)):
            reply = self.client.post(self.to_math, json={"text": "Hi"}, headers={"Origin": origin})
            self.assertEqual(reply.status_code, expected)

    def test_a_new_teacher_continues_and_the_earlier_one_stops(self):
        path = self.start("First question")
        self.write(MATH_TEACHER, path, "First answer")
        self.save(taught(5, "B", "Math", "fakema1", NEW_TEACHER, "Mrs New"), SCIENCE, OMARS_MATH)
        self.assertEqual(self.call(MATH_TEACHER, "GET", path).status_code, 404)
        self.assertEqual(self.call(MATH_TEACHER, "POST", path, {"text": "Still here"}).status_code, 404)
        self.assertEqual(self.inbox(MATH_TEACHER), [])
        self.assertTrue(self.status(MATH_TEACHER)["teaches"])  # The class in 7 A is still theirs.

        waiting = self.call(FATHER, "GET", self.to_math).json()
        self.assertEqual((waiting["teacher"], waiting["can_write"], len(waiting["messages"])), ("Mrs New", False, 2))
        self.assertEqual(waiting["messages"][1]["sender"], f"Google {MATH_TEACHER}")
        self.assertEqual(self.status(NEW_TEACHER)["unread_as_teacher"], 1)
        self.write(NEW_TEACHER, path, "I teach Math now")
        self.assertEqual([item["sender"] for item in self.call(FATHER, "GET", self.to_math).json()["messages"]],
                         ["Google 1", f"Google {MATH_TEACHER}", "Mrs New"])

        # A class that leaves the file hides its conversation. It returns with the class.
        self.save(SCIENCE, OMARS_MATH)
        self.assertEqual((self.inbox(NEW_TEACHER), self.call(FATHER, "GET", self.to_math).status_code), ([], 404))
        self.save(taught(5, "B", "Math", "fakema2", NEW_TEACHER, "Mrs New"), SCIENCE, OMARS_MATH)
        self.status(NEW_TEACHER)
        self.assertEqual(len(self.call(NEW_TEACHER, "GET", path).json()["messages"]), 3)

    def test_a_teacher_with_a_new_class_is_reached_at_once(self):
        self.status(MATH_TEACHER)
        self.save(MATH, SCIENCE, OMARS_MATH, taught(5, "B", "Art", "fakeart", MATH_TEACHER))
        listed = self.call(FATHER, "GET", f"/children/{self.maya}/teachers").json()
        self.assertEqual({item["subject"]: item["active"] for item in listed},
                         {"Math": True, "Science": False, "Art": True})
        self.assertEqual([item["teacher_active"] for item in self.client.get("/admin/classes").json()],
                         [True, False, True, True])

    def test_gmail_spellings_of_the_teachers_address_match(self):
        with self.sessions.begin() as session:
            session.get(AppUser, NEW_TEACHER).encrypted_email = self.cipher.encrypt("Fake.Teacher@gmail.com")
        rows = taught(5, "B", "Math", "fakema1", MATH_TEACHER)
        self.save([*rows[:-1], "faketeacher+school@googlemail.com"], SCIENCE)
        self.assertTrue(self.status(NEW_TEACHER)["teaches"])

    def test_a_teacher_with_children_has_both_sides_and_never_writes_to_themselves(self):
        self.submit(self.family.token, MATH_TEACHER, MAYA)
        self.status(SCIENCE_TEACHER)
        path = self.start("From the father")
        # As a parent: the child's other subjects, and not their own.
        self.assertEqual(self.call(MATH_TEACHER, "GET", "/children").json(), [{"child_id": str(self.maya), "name": MAYA}])
        listed = self.call(MATH_TEACHER, "GET", f"/children/{self.maya}/teachers").json()
        self.assertEqual([item["subject"] for item in listed], ["Science"])
        self.assertEqual(self.call(MATH_TEACHER, "GET", self.to_math).status_code, 404)
        self.assertEqual(self.call(MATH_TEACHER, "POST", self.to_math, {"text": "To me"}).status_code, 404)
        to_science = f"/children/{self.maya}/teachers/{self.science}/messages"
        self.write(MATH_TEACHER, to_science, "As a parent")
        science = f"/teacher/conversations/{self.inbox(SCIENCE_TEACHER)[0]['conversation_id']}"
        self.write(SCIENCE_TEACHER, science, "To the family")
        # As a teacher: the other parent's message. The two numbers do not mix.
        self.assertEqual(self.status(MATH_TEACHER),
                         {"teaches": True, "unread_as_teacher": 1, "unread_by_child": {str(self.maya): 1}})
        self.assertEqual([item["subject"] for item in self.inbox(MATH_TEACHER)], ["Math"])
        self.assertEqual(self.call(MATH_TEACHER, "GET", science).status_code, 404)
        self.write(MATH_TEACHER, path, "As the teacher")

        # Leaving the school as a teacher ends only that side.
        self.save(taught(5, "B", "Math", "fakema1", NEW_TEACHER), SCIENCE, taught(7, "A", "Math", "fakema7", NEW_TEACHER))
        self.assertFalse(self.status(MATH_TEACHER)["teaches"])
        self.assertEqual(self.inbox(MATH_TEACHER), [])
        self.assertEqual(self.call(MATH_TEACHER, "GET", to_science).status_code, 200)

    def test_the_inbox_needs_a_sign_in_every_30_days_but_children_do_not(self):
        self.submit(self.family.token, MATH_TEACHER, MAYA)
        path = self.start()
        to_science = f"/children/{self.maya}/teachers/{self.science}/messages"
        self.now += timedelta(days=30)
        self.assertEqual(self.call(MATH_TEACHER, "GET", path).status_code, 200)
        self.now += timedelta(seconds=1)
        for method, target in (("GET", path), ("POST", path), ("GET", "/teacher/conversations")):
            reply = self.call(MATH_TEACHER, method, target, {"text": "Hi"} if method == "POST" else None)
            self.assertEqual((reply.status_code, reply.json()["detail"]), (403, {"code": "sign_in_again"}))
        for target in ("/children", to_science, f"/children/{self.maya}/homework"):
            self.assertEqual(self.call(MATH_TEACHER, "GET", target).status_code, 200)

    def test_access_ends_with_the_child_the_member_and_the_term(self):
        path = self.start()
        self.families.remove_member(self.family.family_id, MOTHER)
        self.assertEqual(self.call(MOTHER, "GET", self.to_math).status_code, 404)
        self.families.remove_child(self.family.family_id, self.maya)
        self.assertEqual(self.call(FATHER, "GET", self.to_math).status_code, 404)
        self.assertEqual((self.call(MATH_TEACHER, "GET", path).status_code, self.inbox(MATH_TEACHER)), (404, []))
        # The family that the child really belongs to does not see what the other one wrote.
        other = self.families.create(1)
        self.submit(other.token, NEW_TEACHER, MAYA)
        self.assertEqual(self.call(NEW_TEACHER, "GET", self.to_math).json()["messages"], [])
        self.write(NEW_TEACHER, self.to_math, "The right family")
        item, = self.inbox(MATH_TEACHER)
        self.assertEqual(item["last_text"], "The right family")

        path = f"/teacher/conversations/{item['conversation_id']}"
        for day, expected in ((date(2027, 6, 15), 200), (date(2027, 6, 16), 404)):
            self.now = self.now.replace(month=day.month, day=day.day)
            self.sign_in_everyone()
            self.assertEqual(self.call(MATH_TEACHER, "GET", path).status_code, expected)
            self.assertEqual(self.call(NEW_TEACHER, "GET", self.to_math).status_code, expected)
        self.assertEqual((self.inbox(MATH_TEACHER), self.status(MATH_TEACHER)["teaches"]), ([], False))

    def test_a_child_who_moves_to_another_section_gets_its_teacher(self):
        self.save(MATH, SCIENCE, taught(7, "A", "Math", "fakema7", NEW_TEACHER, "Mrs New"))
        path = self.start()
        self.load([ListedStudent("7", "A", item.name) if item.name == MAYA else item for item in STUDENTS])
        self.assertEqual(self.call(MATH_TEACHER, "GET", path).status_code, 404)
        self.assertEqual(self.status(NEW_TEACHER)["unread_as_teacher"], 1)
        moved, = self.call(FATHER, "GET", f"/children/{self.maya}/teachers").json()
        self.assertEqual((moved["class_id"], moved["teacher"], moved["started"]), (self.omars_math, "Mrs New", True))

    def test_the_length_the_rate_and_the_shown_messages_are_limited(self):
        path = self.start("x" * MAX_MESSAGE_LENGTH)
        for content in ("", " \n ", "x" * (MAX_MESSAGE_LENGTH + 1), "\ud800", None, 5):
            for user, target in ((FATHER, self.to_math), (MATH_TEACHER, path)):
                reply = self.client.post(
                    target, content=json.dumps({"text": content}),
                    headers={"Authorization": f"Bearer session-{user}", "Content-Type": "application/json"})
                self.assertEqual(reply.status_code, 422, content)
                self.assertNotIn("xxx", reply.text)  # A refused message is not repeated in the answer.
        for number in range(FAMILY_HOURLY_LIMIT - 1):
            self.write(FATHER, self.to_math, str(number))
        refused = self.call(FATHER, "POST", self.to_math, {"text": "One more"})
        self.assertEqual((refused.status_code, refused.json()["detail"]), (409, {"code": "too_many_messages"}))
        self.write(MOTHER, self.to_math, "Another account")
        for number in range(FAMILY_HOURLY_LIMIT + 1):
            self.write(MATH_TEACHER, path, str(number))
        self.now += timedelta(hours=1)
        self.write(FATHER, self.to_math, "Later")

        with self.sessions.begin() as session:
            session.add_all(
                Message(conversation_id=1, sender_user_id=FATHER, from_teacher=False, sent_at=self.now,
                        encrypted_text=self.cipher.encrypt(f"Old {number}"))
                for number in range(MAX_SHOWN_MESSAGES)
            )
        shown = self.call(FATHER, "GET", self.to_math).json()
        self.assertEqual((len(shown["messages"]), shown["older_hidden"], shown["messages"][0]["text"],
                          shown["messages"][-1]["text"]),
                         (MAX_SHOWN_MESSAGES, True, "Old 0", f"Old {MAX_SHOWN_MESSAGES - 1}"))

    def test_the_inbox_shows_new_messages_first_and_then_the_latest(self):
        self.status(MATH_TEACHER)
        omar, = (child.id for child in self.families.children_of(OMARS_PARENT))
        other, = (child.id for child in self.families.children_of(STRANGER))
        for user, path in ((FATHER, self.to_math), (STRANGER, f"/children/{other}/teachers/{self.math}/messages"),
                           (OMARS_PARENT, f"/children/{omar}/teachers/{self.omars_math}/messages")):
            self.write(user, path, "A long question " * 20)
            self.now += timedelta(minutes=1)
        items = self.inbox(MATH_TEACHER)
        self.assertEqual([item["student"] for item in items], [OMAR, OTHER, MAYA])
        self.assertEqual({len(item["last_text"]) for item in items}, {MAX_PREVIEW_LENGTH})
        for item in items[:2]:
            self.call(MATH_TEACHER, "GET", f"/teacher/conversations/{item['conversation_id']}")
        self.assertEqual([item["student"] for item in self.inbox(MATH_TEACHER)], [MAYA, OMAR, OTHER])

    def test_a_message_never_appears_after_a_later_one(self):
        # Otherwise the reader of the later one would never be told about the earlier one.
        self.start()
        with ThreadPoolExecutor(1) as pool:
            with self.sessions.begin() as session:
                session.add(Message(conversation_id=1, sender_user_id=MOTHER, from_teacher=False, sent_at=self.now,
                                    encrypted_text=self.cipher.encrypt("Second")))
                session.flush()
                third = pool.submit(self.messages.write_as_family, FATHER, self.maya, self.math, "Third")
                with self.assertRaises(TimeoutError):
                    third.result(timeout=0.5)
            self.assertEqual([item.text for item in third.result().messages], ["A question", "Second", "Third"])

    def test_the_first_messages_of_two_parents_share_one_conversation(self):
        self.status(MATH_TEACHER)
        with ThreadPoolExecutor(2) as pool:
            work = [pool.submit(self.messages.write_as_family, user, self.maya, self.math, f"From {user}")
                    for user in (FATHER, MOTHER)]
            for item in work:
                self.assertIsNotNone(item.result())
        conversation, = self.inbox(MATH_TEACHER)
        self.assertEqual(conversation["unread"], 2)

    def test_the_text_is_encrypted_and_stays_out_of_logs_and_the_audit_trail(self):
        with self.assertNoLogs("app"):
            path = self.start("Private words")
            self.write(MATH_TEACHER, path, "Private answer")
        with self.engine.connect() as connection:
            stored = [bytes(item) for item in connection.execute(text("SELECT encrypted_text FROM message")).scalars()]
            events = connection.execute(text("SELECT action, details::text FROM audit_event")).all()
        self.assertEqual(len(stored), 2)
        for item in stored:
            self.assertNotIn(b"Private", item)
        self.assertIn(("join_classes", '{"classes": 2}'), [tuple(item) for item in events])
        self.assertNotIn("Private", str(events))
        self.assertNotIn("example.test", str(events))
        shown = self.messages.read_as_family(FATHER, self.maya, self.math)
        for secret in ("Private", MAYA, "Mr Math", "Google"):
            self.assertNotIn(secret, repr(shown) + repr(self.messages.inbox(MATH_TEACHER)))

    def test_a_deleted_account_leaves_its_messages_without_a_name(self):
        path = self.start()
        self.write(MATH_TEACHER, path, "An answer")
        for user in (FATHER, MATH_TEACHER):
            self.client.post(f"/admin/accounts/{user}/delete", headers=ORIGIN)
        shown = self.call(MOTHER, "GET", self.to_math).json()
        self.assertEqual([(item["text"], item["sender"], item["mine"]) for item in shown["messages"]],
                         [("A question", None, False), ("An answer", None, False)])
        self.assertFalse(shown["can_write"])
        self.assertEqual(self.call(MOTHER, "POST", self.to_math, {"text": "Hi"}).status_code, 409)


class ReviewTests(MessageCase):
    def find(self, name=""):
        return self.post("/conversations/find", {"name": name}).json()

    def test_the_administrator_finds_conversations_without_their_text(self):
        self.status(SCIENCE_TEACHER)
        start = self.now
        omar, = (child.id for child in self.families.children_of(OMARS_PARENT))
        other, = (child.id for child in self.families.children_of(STRANGER))
        to_omars, to_others = (f"/children/{omar}/teachers/{self.omars_math}/messages",
                               f"/children/{other}/teachers/{self.math}/messages")
        path = self.start("Secret text")
        self.write(MATH_TEACHER, path, "Secret text")
        for hours, user, target in (
            (1, OMARS_PARENT, to_omars), (2, FATHER, self.to_math), (3, STRANGER, to_others),
            (4, OMARS_PARENT, to_omars),  # The wait counts from the first message without an answer.
            (5, FATHER, f"/children/{self.maya}/teachers/{self.science}/messages"),
        ):
            self.now = start + timedelta(hours=hours)
            self.write(user, target, "Secret text")
        for teacher, student in ((MATH_TEACHER, OTHER), (SCIENCE_TEACHER, MAYA)):
            self.now += timedelta(hours=1)
            waiting, = (item for item in self.inbox(teacher) if item["student"] == student)
            self.write(teacher, f"/teacher/conversations/{waiting['conversation_id']}", "Secret text")

        found = self.find()
        self.assertEqual((found["total"], found["waiting"], found["more"]), (4, 2, False))
        self.assertEqual(
            [(item["student"], item["subject"], item["teacher"], item["messages"],
              item["waiting_since"] and datetime.fromisoformat(item["waiting_since"]) - start)
             for item in found["conversations"]],
            [(OMAR, "Math", "Mr Math", 2, timedelta(hours=1)), (MAYA, "Math", "Mr Math", 3, timedelta(hours=2)),
             (MAYA, "Science", "Ms Science", 2, None), (OTHER, "Math", "Mr Math", 2, None)])
        self.assertNotIn("Secret", json.dumps(found))
        self.assertEqual([item["student"] for item in self.find("fakename omar")["conversations"]], [OMAR])
        self.assertEqual([self.find(name)["conversations"] for name in ("nobody", "o")], [[], []])
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(AuditEvent).where(AuditEvent.action == "open_conversation")).all(), [])

    def test_a_long_result_is_cut(self):
        family = self.family.family_id
        with self.sessions.begin() as session:
            talks = [Conversation(family_id=family, student_id=self.maya, subject=f"S{n}", subject_key=f"s{n}")
                     for n in range(MAX_FOUND_CONVERSATIONS + 1)]
            session.add_all(talks)
            session.flush()
            session.add_all(Message(conversation_id=talk.id, from_teacher=False, sent_at=self.now,
                                    encrypted_text=self.cipher.encrypt("Hi")) for talk in talks)
        found = self.find()
        self.assertEqual((found["total"], len(found["conversations"]), found["more"]),
                         (MAX_FOUND_CONVERSATIONS + 1, MAX_FOUND_CONVERSATIONS, True))

    def test_every_opening_is_recorded_and_changes_nothing_for_others(self):
        self.start("Private words")
        conversation, = self.find()["conversations"]
        opened = self.post(f"/conversations/{conversation['conversation_id']}/open")
        self.assertEqual((opened.json()["can_write"], opened.json()["messages"][0]["text"]), (False, "Private words"))
        self.assertEqual(self.status(MATH_TEACHER)["unread_as_teacher"], 1)
        with self.sessions() as session:
            event, = session.scalars(select(AuditEvent).where(AuditEvent.action == "open_conversation"))
        self.assertEqual((event.actor_user_id, event.details), (ADMIN, {"conversation_id": conversation["conversation_id"]}))
        missing = self.post("/conversations/999/open")
        self.assertEqual((missing.status_code, missing.json()["detail"]), (409, {"code": "no_conversation"}))

        # The conversation of a removed subject is hidden from both sides, and the school can still find it.
        self.save(SCIENCE, OMARS_MATH)
        kept, = self.find()["conversations"]
        self.assertEqual((kept["subject"], kept["teacher"]), ("Math", ""))
        self.assertEqual(self.post(f"/conversations/{kept['conversation_id']}/open").json()["subject"], "Math")

    def test_conversations_are_deleted_with_the_student_list(self):
        self.start()
        retention = Retention(self.sessions, clock=lambda: self.now)
        for day, expected in ((date(2027, 10, 13), 0), (date(2027, 10, 14), 1)):
            self.now = self.now.replace(month=day.month, day=day.day)
            self.assertEqual(retention.preview().conversations, expected)
        retention.delete(retention.preview())
        with self.sessions() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Conversation)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Message)), 0)

    def test_moving_to_the_next_term_starts_without_the_earlier_messages(self):
        self.start()
        self.lists.set_term("Next term", date(2027, 8, 1), date(2027, 12, 31))
        self.now = self.now.replace(month=9)
        self.sign_in_everyone()
        self.load(STUDENTS)
        self.save(MATH)
        self.families.carry_over()
        child = self.families.children_of(FATHER)[0].id
        listed, = self.call(FATHER, "GET", f"/children/{child}/teachers").json()
        self.assertEqual((listed["active"], listed["started"]), (True, False))
        self.assertEqual(self.inbox(MATH_TEACHER), [])
        # Nobody can open the earlier term's messages, and they are deleted with its student list.
        self.assertEqual(self.find()["total"], 0)
        self.assertEqual(self.post("/conversations/1/open").status_code, 409)
        self.assertEqual(Retention(self.sessions, clock=lambda: self.now).preview().conversations, 1)
