import io
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select, update

from app.models import (
    AppUser, AuditEvent, ClassInvite, ClassPost, Family, FamilyChild, FamilyMember, Student, Term, UserSession,
)
from app.retention import Due, Retention, RetentionError, main
from test_families import LINA, MAYA, OMAR, STUDENTS, FamilyCase

NOTHING = Due(0, 0, 0, 0)


class RetentionTests(FamilyCase):
    def setUp(self):
        super().setUp()
        self.retention = Retention(self.sessions, clock=lambda: self.now)
        with self.sessions.begin() as session:
            session.execute(update(AppUser).values(created_at=self.now, last_sign_in_at=self.now))
            session.execute(update(AuditEvent).values(created_at=self.now))

    def count(self, model):
        with self.sessions() as session:
            return session.scalar(select(func.count()).select_from(model))

    def only_lists(self):
        due = self.retention.preview()
        return due.students, due.families

    def next_term(self, students):
        self.lists.set_term("Next term", date(2027, 9, 1), date(2028, 1, 15))
        self.load(students)

    def test_a_list_is_kept_for_120_days_after_the_term(self):
        self.submit(self.families.create(1).token, 1, MAYA)
        for now, expected in (
            (self.now, (0, 0)),
            (datetime(2027, 10, 13, 20, 59, tzinfo=UTC), (0, 0)),  # 23:59 in Amman on day 120.
            (datetime(2027, 10, 13, 21, 0, tzinfo=UTC), (len(STUDENTS), 1)),
        ):
            with self.subTest(now=now):
                self.now = now
                self.assertEqual(self.only_lists(), expected)
        self.assertEqual((self.count(Student), self.count(Family)), (len(STUDENTS), 1))

        self.retention.delete(self.retention.preview())
        for model in (Student, Family, FamilyMember, FamilyChild):
            self.assertEqual(self.count(model), 0)
        self.assertEqual((self.count(Term), self.count(AppUser)), (1, 9))

    def test_an_earlier_list_is_deleted_once_every_family_has_moved(self):
        moving, waiting = self.families.create(1), self.families.create(1)
        self.submit(moving.token, 1, MAYA)
        self.submit(waiting.token, 2, OMAR)
        self.now = datetime(2027, 9, 2, 9, tzinfo=UTC)
        self.next_term([STUDENTS[0], STUDENTS[2]])
        self.assertEqual(self.only_lists(), (0, 0))
        self.families.carry_over()
        self.assertEqual(self.only_lists(), (0, 0))  # One family still waits for the administrator.

        self.now = datetime(2027, 10, 20, 9, tzinfo=UTC)
        self.assertEqual(self.only_lists(), (len(STUDENTS), 1))
        self.retention.delete(self.retention.preview())
        self.assertEqual((self.count(Student), self.members()), (2, [(moving.family_id, 1)]))
        self.assertEqual(list(self.families.child_names(1).values()), [MAYA])

    def test_without_waiting_families_only_the_earlier_list_is_due(self):
        self.submit(self.families.create(1).token, 1, MAYA)
        self.now = datetime(2027, 9, 2, 9, tzinfo=UTC)
        self.next_term(STUDENTS[:2])
        self.families.carry_over()
        self.assertEqual(self.only_lists(), (len(STUDENTS), 0))

    def test_a_later_list_without_families_is_not_finished(self):
        self.next_term(STUDENTS[:2])
        self.lists.set_term("Fake term", date(2027, 1, 31), date(2027, 6, 15))
        self.assertEqual(self.only_lists(), (0, 0))

    def test_accounts_and_audit_events_are_deleted_after_a_year(self):
        token = self.families.create(1).token
        self.submit(token, 1, LINA)
        year = timedelta(days=365)
        with self.sessions.begin() as session:
            session.get(AppUser, 1).last_sign_in_at = self.now - year - timedelta(minutes=1)
            session.get(AppUser, 2).last_sign_in_at = self.now - year
            unused = session.get(AppUser, 3)
            unused.last_sign_in_at, unused.created_at = None, self.now - year - timedelta(minutes=1)
            session.add(UserSession(token_hash="f" * 64, user_id=1, client="web",
                                    signed_in_at=self.now - year, expires_at=self.now))
            session.add_all([
                AuditEvent(action="old", created_at=self.now - year - timedelta(minutes=1)),
                AuditEvent(action="recent", created_at=self.now - year),
            ])
        due = self.retention.preview()
        self.assertEqual(due, Due(0, 0, 2, 1))
        self.retention.delete(due)
        with self.sessions() as session:
            self.assertEqual(session.scalars(select(AppUser.id).order_by(AppUser.id)).all(), [2, 4, 5, 6, 7, 8, 9])
            actions = session.scalars(select(AuditEvent.action)).all()
            event = session.scalar(select(AuditEvent).where(AuditEvent.action == "apply_retention"))
        self.assertNotIn("old", actions)
        self.assertIn("recent", actions)
        self.assertEqual(event.details, {"students": 0, "families": 0, "accounts": 2, "audit_events": 1,
                                         "class_links": 0, "class_posts": 0, "conversations": 0})
        self.assertEqual((self.count(UserSession), self.members(), self.child_count()), (0, [], 1))

    def test_posts_are_deleted_when_their_term_ends_or_is_replaced(self):
        def add_posts(term_id):
            with self.sessions.begin() as session:
                section = session.scalar(select(Student.section_id).where(Student.term_id == term_id).limit(1))
                item = ClassInvite(term_id=term_id, section_id=section, subject="Math", subject_key="math", position=0,
                                   encrypted_link=b"fake", encrypted_code=b"fake", read_at=self.now)
                session.add(item)
                session.flush()
                session.add_all(ClassPost(class_invite_id=item.id, kind="material", post_id=str(number),
                                          topic="lessons", published_at=self.now) for number in range(3))

        def read_times():
            with self.sessions() as session:
                return session.scalars(select(ClassInvite.read_at).order_by(ClassInvite.id)).all()

        add_posts(1)
        for now, expected in ((datetime(2027, 6, 15, 20, 59, tzinfo=UTC), 0), (datetime(2027, 6, 15, 21, 0, tzinfo=UTC), 3)):
            self.now = now
            self.assertEqual(self.retention.preview().class_posts, expected)
        self.assertNotIn(None, read_times())
        self.retention.delete(self.retention.preview())
        self.assertEqual((self.count(ClassPost), self.count(ClassInvite), read_times()), (0, 1, [None]))

        self.now = datetime(2027, 3, 1, 9, tzinfo=UTC)
        self.next_term(STUDENTS[:2])
        add_posts(2)
        self.assertEqual(self.retention.preview().class_posts, 0)
        self.lists.set_term("Fake term", date(2027, 1, 31), date(2027, 6, 15))
        self.assertEqual(self.retention.preview().class_posts, 3)

    def test_nothing_is_deleted_when_the_records_changed(self):
        self.now = datetime(2027, 12, 1, 9, tzinfo=UTC)
        with self.assertRaises(RetentionError):
            self.retention.delete(NOTHING)
        self.assertEqual(self.count(Student), len(STUDENTS))

    def run_command(self, command, answer="yes"):
        output = io.StringIO()
        return main([command], output, self.retention, lambda prompt: answer), output.getvalue()

    def test_the_command_deletes_only_after_yes(self):
        self.assertEqual(self.run_command("delete")[0], 0)
        self.now = datetime(2027, 12, 1, 9, tzinfo=UTC)
        for command, answer, status in (("check", "yes", 0), ("delete", "no", 1)):
            result, output = self.run_command(command, answer)
            self.assertEqual(result, status)
            self.assertIn(f"{len(STUDENTS)} students", output)
            self.assertIn("Nothing was deleted.", output)
            self.assertEqual(self.count(Student), len(STUDENTS))
        self.assertIn("The records were deleted.", self.run_command("delete")[1])
        self.assertEqual(self.count(Student), 0)

    def test_the_nightly_schedule_deletes_without_a_question(self):
        def ask(prompt):
            self.fail("Nobody is there to answer.")

        self.now = datetime(2027, 12, 1, 9, tzinfo=UTC)
        for expected in ("The records were deleted.", "Nothing was deleted."):
            output = io.StringIO()
            self.assertEqual(main(["delete", "--yes"], output, self.retention, ask), 0)
            self.assertIn(expected, output.getvalue())
        self.assertEqual(self.count(Student), 0)
