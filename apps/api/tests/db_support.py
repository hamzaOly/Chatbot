"""Shared setup for tests that need the migrated local test database."""

import os
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.db import make_engine, make_session_factory


TEST_URL = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg:///al_safwa_test")
API_DIR = Path(__file__).resolve().parents[1]
TABLES = {
    "reader_account", "oauth_state", "sync_run", "app_user", "user_session", "sign_in_nonce", "audit_event",
    "term", "holiday", "section", "student", "family", "family_member", "family_child",
    "class_invite", "enrollment", "class_post", "conversation", "message", "conversation_read",
}


def alembic_config() -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", TEST_URL)
    config.attributes["configure_logging"] = False
    return config


class MigratedDatabaseCase(unittest.TestCase):
    """Migrates the test database once per class and empties the tables before each test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        with self.engine.begin() as connection:
            connection.execute(text(f"TRUNCATE {', '.join(sorted(TABLES))} RESTART IDENTITY"))
        self.sessions = make_session_factory(self.engine)
