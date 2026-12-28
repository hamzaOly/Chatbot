from datetime import UTC, date, datetime, timedelta

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from cryptography.fernet import Fernet
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.crypto import TokenCipher
from app.db import Base
from app.models import (
    AppUser, AuditEvent, ClassInvite, ClassPost, Conversation, ConversationRead, Family, FamilyChild, FamilyMember,
    Holiday, Message, OAuthState, ReaderAccount, Section, Student, SyncRun, Term, UserSession,
)
from db_support import TABLES, MigratedDatabaseCase


TOKEN = "fake-refresh-token"


def user(user_id=1, subject="fake-user-1", role="parent", status="active"):
    return AppUser(id=user_id, google_subject=subject, role=role, status=status, encrypted_email=b"fake")


def user_session(token_hash="b" * 64, user_id=1, client="web"):
    now = datetime.now(UTC)
    return UserSession(token_hash=token_hash, user_id=user_id, client=client, signed_in_at=now,
                       expires_at=now + timedelta(days=120))


def reader(number=1, subject="fake-subject-1", status="linked", token=b"fake-ciphertext"):
    return ReaderAccount(
        account_number=number, google_subject=subject, status=status,
        encrypted_refresh_token=token, granted_scopes="openid",
    )


def term(term_id=1, name="Fake term", ends_on=date(2027, 6, 30), is_current=True):
    return Term(id=term_id, name=name, starts_on=date(2027, 1, 1), ends_on=ends_on, is_current=is_current)


def school():
    return [term(), Section(id=1, grade="5", name="B", name_key="b")]


def student(student_id=1, name_hash="c" * 64):
    return Student(id=student_id, term_id=1, section_id=1, encrypted_name=b"fake", name_hash=name_hash)


def family(family_id=1, seats=2, link_hash=None):
    return Family(id=family_id, term_id=1, seats=seats, link_hash=link_hash)


def class_invite():
    return ClassInvite(id=1, term_id=1, section_id=1, subject="Math", subject_key="math", position=0,
                       encrypted_link=b"fake", encrypted_code=b"fake")


def class_post(kind="coursework", topic="homework", class_invite_id=1, post_id="1"):
    return ClassPost(class_invite_id=class_invite_id, kind=kind, post_id=post_id, topic=topic,
                     published_at=datetime.now(UTC))


def conversation(conversation_id=1):
    return Conversation(id=conversation_id, family_id=1, student_id=1, subject="Math", subject_key="math")


def message(message_id=1, sender=1, from_teacher=False, conversation_id=1):
    return Message(id=message_id, conversation_id=conversation_id, sender_user_id=sender, from_teacher=from_teacher,
                   encrypted_text=b"fake", sent_at=datetime.now(UTC))


class DatabaseTests(MigratedDatabaseCase):
    def test_migration_matches_the_models(self):
        with self.engine.connect() as connection:
            self.assertTrue(TABLES <= set(inspect(connection).get_table_names()))
            self.assertEqual(compare_metadata(MigrationContext.configure(connection), Base.metadata), [])

    def test_downgrade_removes_the_tables_and_upgrade_restores_them(self):
        command.downgrade(self.config, "base")
        with self.engine.connect() as connection:
            self.assertFalse(TABLES & set(inspect(connection).get_table_names()))
        command.upgrade(self.config, "head")
        with self.engine.connect() as connection:
            self.assertTrue(TABLES <= set(inspect(connection).get_table_names()))

    def test_announcements_change_their_topic_with_the_database_version(self):
        with self.sessions.begin() as session:
            for rows in (school(), [class_invite()], [
                class_post(), class_post("material", "lessons"), class_post("announcement", "homework"),
                class_post("announcement", "exams", post_id="2"),
                class_post("announcement", "announcements", post_id="3"),
            ]):
                session.add_all(rows)
                session.flush()
        self.addCleanup(command.upgrade, self.config, "head")
        for move, version, announced in ((command.downgrade, "0006", "lessons"),
                                         (command.upgrade, "head", "announcements")):
            move(self.config, version)
            with self.engine.connect() as connection:
                stored = connection.execute(text("SELECT kind, topic FROM class_post ORDER BY kind, post_id")).all()
            self.assertEqual([tuple(item) for item in stored], [
                ("announcement", "homework"), ("announcement", announced), ("announcement", announced),
                ("coursework", "homework"), ("material", "lessons")])

    def test_only_ciphertext_reaches_the_database(self):
        cipher = TokenCipher(Fernet.generate_key())
        with self.sessions.begin() as session:
            session.add(reader(token=cipher.encrypt(TOKEN)))
        with self.engine.connect() as connection:
            stored = connection.execute(text("SELECT encrypted_refresh_token FROM reader_account")).scalar_one()
        self.assertNotIn(TOKEN.encode(), bytes(stored))
        self.assertEqual(cipher.decrypt(bytes(stored)).value, TOKEN)

    def test_constraints_reject_invalid_rows(self):
        expires = datetime.now(UTC) + timedelta(minutes=10)
        cases = {
            "account number above 4": [reader(number=5)],
            "duplicate account number": [reader(), reader(subject="fake-subject-2")],
            "duplicate Google account": [reader(), reader(number=2)],
            "unknown status": [reader(status="active")],
            "OAuth state for account 0": [
                OAuthState(state_hash="a" * 64, account_number=0,
                           encrypted_code_verifier=b"fake", expires_at=expires)
            ],
            "unknown sync status": [SyncRun(status="done")],
            "unknown sync kind": [SyncRun(status="running", kind="other")],
            "unknown post kind": [school(), [class_invite()], class_post(kind="quiz")],
            "unknown post topic": [school(), [class_invite()], class_post(topic="other")],
            "post of a missing class": [class_post(class_invite_id=999)],
            "same post twice": [school(), [class_invite()], [class_post()], class_post()],
            "unknown user role": [user(role="owner")],
            "unknown user status": [user(status="locked")],
            "duplicate signed-in Google account": [user(), user(user_id=2)],
            "unknown session client": [user(), user_session(client="ios")],
            "session for a missing user": [user_session(user_id=999)],
            "duplicate session token": [user(), user_session(), user_session()],
            "term that ends before it starts": [term(ends_on=date(2026, 1, 1))],
            "two current terms": [term(), term(term_id=2, name="Other")],
            "holiday that ends before it starts": [[term()], Holiday(
                term_id=1, name="Fake day", starts_on=date(2027, 3, 2), ends_on=date(2027, 3, 1))],
            "same student twice in a section": [school(), student(), student(student_id=2)],
            "family without seats": [school(), family(seats=0)],
            "two families with one link": [school(), family(link_hash="d" * 64),
                                           family(family_id=2, link_hash="d" * 64)],
            "student in two families": [school(), [student(), family(), family(family_id=2)],
                                        FamilyChild(family_id=1, student_id=1),
                                        FamilyChild(family_id=2, student_id=1)],
            "two conversations about one subject": [school(), [student(), family()], [conversation()], conversation(2)],
            "conversation of a missing student": [school(), [family()], conversation()],
            "message in a missing conversation": [[user()], message()],
        }
        for name, rows in cases.items():
            with self.subTest(name):
                session = self.sessions()
                try:
                    # A nested list holds valid rows that the later rows depend on.
                    for row in rows:
                        if isinstance(row, list):
                            session.add_all(row)
                            session.flush()
                    session.add_all(row for row in rows if not isinstance(row, list))
                    with self.assertRaises(IntegrityError):
                        session.flush()
                finally:
                    session.rollback()
                    session.close()

    def test_deleting_a_user_removes_sessions_and_keeps_the_audit_trail(self):
        with self.sessions.begin() as session:
            session.add_all([user(), user_session()])
            session.flush()
            session.add(AuditEvent(actor_user_id=1, target_user_id=1, action="revoke_sessions"))
        with self.sessions.begin() as session:
            session.delete(session.get(AppUser, 1))
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text("SELECT count(*) FROM user_session")).scalar_one(), 0)
            event = connection.execute(text("SELECT actor_user_id, target_user_id, details FROM audit_event")).one()
        self.assertEqual(tuple(event), (None, None, {}))

    def test_deleting_a_student_or_user_removes_only_their_family_link(self):
        with self.sessions.begin() as session:
            session.add_all([*school(), user()])
            session.flush()
            session.add_all([student(), family()])
            session.flush()
            session.add_all([FamilyChild(family_id=1, student_id=1), FamilyMember(family_id=1, user_id=1)])
        with self.sessions.begin() as session:
            session.delete(session.get(Student, 1))
            session.delete(session.get(AppUser, 1))
        with self.sessions() as session:
            self.assertIsNone(session.get(FamilyChild, (1, 1)))
            self.assertIsNone(session.get(FamilyMember, (1, 1)))
            self.assertIsNotNone(session.get(Family, 1))

    def test_messages_outlive_accounts_and_are_deleted_with_the_student(self):
        with self.sessions.begin() as session:
            session.add_all([*school(), user(), user(user_id=2, subject="fake-teacher")])
            session.flush()
            invite = class_invite()
            invite.teacher_user_id = 2
            session.add_all([student(), family(), invite])
            session.flush()
            session.add(conversation())
            session.flush()
            session.add_all([message(), message(2, sender=2, from_teacher=True),
                             ConversationRead(conversation_id=1, user_id=2, last_message_id=1)])
        with self.sessions.begin() as session:
            session.delete(session.get(AppUser, 1))
            session.delete(session.get(AppUser, 2))
        with self.sessions.begin() as session:
            self.assertIsNone(session.get(ClassInvite, 1).teacher_user_id)
            self.assertIsNone(session.get(ConversationRead, (1, 2)))
            self.assertEqual([session.get(Message, number).sender_user_id for number in (1, 2)], [None, None])
            session.delete(session.get(Student, 1))
        with self.engine.connect() as connection:
            for table in ("conversation", "message"):
                self.assertEqual(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one(), 0)

    def test_sync_run_defaults(self):
        with self.sessions.begin() as session:
            run = SyncRun(status="running")
            session.add(run)
        with self.sessions() as session:
            stored = session.get(SyncRun, run.id)
            self.assertEqual(stored.counts, {})
            self.assertIsNotNone(stored.started_at.tzinfo)

    def test_sql_logs_hide_bound_values(self):
        cipher = TokenCipher(Fernet.generate_key())
        ciphertext = cipher.encrypt(TOKEN)
        with self.assertLogs("sqlalchemy.engine.Engine", level="INFO") as logs:
            with self.sessions.begin() as session:
                session.add(reader(token=ciphertext))
        output = "\n".join(logs.output)
        self.assertIn("INSERT INTO reader_account", output)
        self.assertIn("parameters hidden", output)
        self.assertNotIn(TOKEN, output)
        self.assertNotIn(ciphertext.decode(), output)
        self.assertNotIn("fake-subject-1", output)
