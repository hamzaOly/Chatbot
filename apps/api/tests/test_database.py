import os
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from cryptography.fernet import Fernet
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError

from app.crypto import TokenCipher
from app.db import Base, make_engine, make_session_factory
from app.models import OAuthState, ReaderAccount, SyncRun


TEST_URL = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg:///al_safwa_test")
API_DIR = Path(__file__).resolve().parents[1]
TABLES = {"reader_account", "oauth_state", "sync_run"}
TOKEN = "fake-refresh-token"


def alembic_config() -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", TEST_URL)
    config.attributes["configure_logging"] = False
    return config


def reader(number=1, subject="fake-subject-1", status="linked", token=b"fake-ciphertext"):
    return ReaderAccount(
        account_number=number, google_subject=subject, status=status,
        encrypted_refresh_token=token, granted_scopes="openid",
    )


class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = make_url(TEST_URL).database or ""
        if not database.endswith("_test"):
            raise RuntimeError("Database tests only run against a database whose name ends in _test.")
        cls.engine = make_engine(TEST_URL)
        try:
            with cls.engine.connect():
                pass
        except OperationalError:
            cls.engine.dispose()
            raise unittest.SkipTest("The local test database is not available.") from None
        cls.config = alembic_config()
        command.downgrade(cls.config, "base")
        command.upgrade(cls.config, "head")

    @classmethod
    def tearDownClass(cls):
        command.downgrade(cls.config, "base")
        cls.engine.dispose()

    def setUp(self):
        with self.engine.begin() as connection:
            connection.execute(text("TRUNCATE reader_account, oauth_state, sync_run RESTART IDENTITY"))
        self.sessions = make_session_factory(self.engine)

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
        }
        for name, rows in cases.items():
            with self.subTest(name):
                session = self.sessions()
                try:
                    session.add_all(rows)
                    with self.assertRaises(IntegrityError):
                        session.flush()
                finally:
                    session.rollback()
                    session.close()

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
