import io
import stat
import subprocess
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from alembic import command
from cryptography.fernet import Fernet
from sqlalchemy import inspect, text

from app.backup import UNFINISHED, BackupError, Backups, main, run_program
from app.models import SyncRun, Term
from db_support import TABLES, TEST_URL, MigratedDatabaseCase

# 02:00 on 1 February in Amman, and still January in UTC.
NOW = datetime(2027, 1, 31, 23, 0, 5, tzinfo=UTC)
NAME = "al-safwa-2027-02-01-020005.backup"


class BackupTests(MigratedDatabaseCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.key = Path(folder.name), Fernet.generate_key()
        self.backups = Backups(self.folder, Fernet(self.key), TEST_URL)
        with self.sessions.begin() as session:
            session.add(Term(name="Fake term", starts_on=date(2027, 1, 31), ends_on=date(2027, 6, 15), is_current=True))
            session.add(SyncRun(kind="posts", status="succeeded", counts={"note": "Fake \u0635\u0641 \N{BLACK STAR}"}))

    def run_main(self, *arguments, **settings):
        environment = {
            "DATABASE_URL": TEST_URL, "BACKUP_DIR": str(self.folder), "BACKUP_KEY": self.key.decode(), **settings}
        output = io.StringIO()
        with patch.dict("os.environ", environment):
            return main(list(arguments), output, NOW), output.getvalue()

    def rows(self):
        with self.engine.connect() as connection:
            return {
                table: connection.execute(text(f"SELECT * FROM {table}")).all()
                for table in sorted({*TABLES, "alembic_version"})
            }

    def empty_the_database(self):
        command.downgrade(self.config, "base")
        with self.engine.begin() as connection:
            connection.execute(text("DROP TABLE alembic_version"))
        # Without the tables the next test could not start.
        self.addCleanup(lambda: inspect(self.engine).has_table("term") or command.upgrade(self.config, "head"))

    def names(self):
        return sorted(path.name for path in self.folder.iterdir())

    def test_a_backup_restores_every_record_into_an_empty_database(self):
        status, output = self.run_main("create")
        self.assertEqual((status, self.names()), (0, [NAME]))
        self.assertRegex(output, r"^Saved al-safwa-2027-02-01-020005\.backup \(0\.\d\d MB\)\. Deleted expired backups: 0\.")
        before = self.rows()
        self.assertEqual((len(before["term"]), len(before["sync_run"])), (1, 1))

        self.empty_the_database()
        self.assertEqual(self.run_main("restore", str(self.folder / NAME)), (0, "The backup was restored.\n"))
        self.assertEqual(self.rows(), before)
        # New records continue after the restored ones.
        with self.sessions.begin() as session:
            session.add(run := SyncRun(kind="posts", status="running"))
            session.flush()
            self.assertGreater(run.id, before["sync_run"][0].id)

    def test_only_the_key_opens_a_file_that_only_the_owner_can_read(self):
        path = self.backups.create(NOW)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        content = path.read_bytes()
        for readable in (b"PGDMP", b"Fake term", b"sync_run"):
            self.assertNotIn(readable, content)
        self.assertTrue(Fernet(self.key).decrypt(content).startswith(b"PGDMP"))
        self.assertNotIn(self.key.decode(), repr(self.backups))

    def test_a_database_with_records_is_never_overwritten(self):
        path = self.backups.create(NOW)
        with self.sessions.begin() as session:
            session.add(SyncRun(kind="posts", status="failed"))
        before = self.rows()
        status, output = self.run_main("restore", str(path))
        self.assertEqual((status, output.count("\n")), (2, 1))
        self.assertRegex(output, "^Nothing was restored. The database must exist and be empty. .* already exists$")
        self.assertEqual(self.rows(), before)

        self.empty_the_database()
        with self.engine.begin() as connection:
            connection.execute(text("CREATE TABLE sync_run (other integer)"))
        try:
            self.assertEqual(self.run_main("restore", str(path))[0], 2)
            self.assertEqual(inspect(self.engine).get_table_names(), ["sync_run"])
        finally:
            with self.engine.begin() as connection:
                connection.execute(text("DROP TABLE sync_run"))

    def test_a_damaged_file_or_another_key_changes_nothing(self):
        path = self.backups.create(NOW)
        damaged = self.folder / "damaged.backup"
        damaged.write_bytes(path.read_bytes()[:-20])
        self.empty_the_database()
        for file, key in ((damaged, self.key), (path, Fernet.generate_key())):
            with self.subTest(file=file.name):
                status, output = self.run_main("restore", str(file), BACKUP_KEY=key.decode())
                self.assertEqual((status, output), (2, "The file is damaged, or it was saved with another key.\n"))
        self.assertEqual(inspect(self.engine).get_table_names(), [])
        self.assertEqual(self.run_main("restore", str(self.folder / "missing.backup"))[0], 2)

    def test_backups_are_kept_for_30_days_and_other_files_forever(self):
        kept = ["al-safwa-2027-01-03-020007.backup", "al-safwa-2020-01-01-020000.backup.txt", "photo-2020-01-01.jpg"]
        expired = ["al-safwa-2027-01-02-235959.backup", "al-safwa-2026-12-01-020000.backup"]
        for name in (*kept, *expired):
            (self.folder / name).write_text("fake", encoding="utf-8")
        status, output = self.run_main("create")
        self.assertEqual((status, self.names()), (0, sorted([*kept, NAME])))
        self.assertIn("Deleted expired backups: 2.", output)

    def test_expired_backups_are_deleted_although_the_new_one_fails(self):
        for name in ("al-safwa-2026-12-01-020000.backup", "al-safwa-2027-01-31-020000.backup"):
            (self.folder / name).write_text("fake", encoding="utf-8")
        status, output = self.run_main("create", DATABASE_URL=TEST_URL.replace("_test", "_missing"))
        self.assertEqual((status, self.names()), (2, ["al-safwa-2027-01-31-020000.backup"]))
        self.assertIn("does not exist", output)

    def test_an_interrupted_backup_never_looks_complete(self):
        with patch("os.fsync", side_effect=OSError(28, "No space left on device")):
            status, output = self.run_main("create")
        self.assertEqual((status, self.names()), (2, [UNFINISHED]))
        self.assertIn("No space left on device", output)
        (self.folder / UNFINISHED).chmod(0o666)
        self.assertEqual(self.run_main("create")[0], 0)
        self.assertEqual(self.names(), [NAME])
        self.assertEqual(stat.S_IMODE((self.folder / NAME).stat().st_mode), 0o600)

    def test_a_disk_that_returns_something_else_is_reported(self):
        with patch.object(Path, "read_bytes", return_value=b"other"), self.assertRaisesRegex(BackupError, "Replace"):
            self.backups.create(NOW)
        self.assertEqual(self.names(), [UNFINISHED])


class BackupSettingsTests(TestCase):
    def test_a_missing_folder_is_an_error_and_is_not_created(self):
        with tempfile.TemporaryDirectory() as root:
            missing = Path(root) / "backups"
            for folder in (str(missing), ""):
                output = io.StringIO()
                environment = {"DATABASE_URL": TEST_URL, "BACKUP_DIR": folder, "BACKUP_KEY": Fernet.generate_key().decode()}
                with self.subTest(folder=folder), patch.dict("os.environ", environment):
                    self.assertEqual(main(["create"], output, NOW), 2)
                    self.assertIn("Is the backup disk connected?", output.getvalue())
            self.assertFalse(missing.exists())

    def test_a_wrong_key_is_an_error(self):
        output = io.StringIO()
        with patch.dict("os.environ", {"DATABASE_URL": TEST_URL, "BACKUP_DIR": ".", "BACKUP_KEY": "short"}):
            self.assertEqual(main(["create"], output, NOW), 2)
        self.assertEqual(output.getvalue(), "The backup key is not a valid Fernet key.\n")

    def test_the_password_is_not_an_argument(self):
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"done", b"")) as run:
            self.assertEqual(run_program("pg_dump", "postgresql+psycopg://fake:fake-secret@db.test:5433/school"), b"done")
        arguments, options = run.call_args
        self.assertEqual(arguments[0][1], "--dbname=postgresql://fake@db.test:5433/school")
        self.assertNotIn("fake-secret", " ".join(arguments[0]))
        self.assertEqual(options["env"]["PGPASSWORD"], "fake-secret")

    def test_a_missing_program_is_reported(self):
        with self.assertRaisesRegex(BackupError, "^no-such-program is not installed.$"):
            run_program("no-such-program", TEST_URL)
