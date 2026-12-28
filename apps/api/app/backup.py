"""Save encrypted backups of the database in a folder on another disk, and restore one of them."""

import argparse
import os
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from sys import stdout
from typing import TextIO

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.engine import URL, make_url

from .crypto import SecretKeyError, read_key
from .db import database_url
from .homework import AMMAN, school_now
from .retention import BACKUP


DEFAULT_KEY_FILE = Path.home() / ".config" / "al-safwa" / "backup.key"
NAME = re.compile(r"al-safwa-(\d{4}-\d{2}-\d{2})-\d{6}\.backup")
# An interrupted backup keeps this name, and the next one replaces it.
UNFINISHED = "unfinished.partial"


class BackupError(Exception):
    """The backup or the restore stopped. The message contains no records."""


def run_program(program: str, url: str, *options: str, content: bytes | None = None) -> bytes:
    """Run one of PostgreSQL's own programs on the database."""
    parsed = make_url(url)
    # Other users of the computer can see the arguments of a program, so the password is not one of them.
    address = URL.create(
        "postgresql", parsed.username, None, parsed.host, parsed.port, parsed.database, parsed.query)
    password = {"PGPASSWORD": parsed.password} if parsed.password else {}
    try:
        result = subprocess.run(
            [program, f"--dbname={address}", "--no-owner", "--no-privileges", *options],
            input=content, capture_output=True, env={**os.environ, **password},
        )
    except FileNotFoundError:
        raise BackupError(f"{program} is not installed.") from None
    if result.returncode:
        # The lines after the first one may repeat stored values.
        reason = result.stderr.decode("utf-8", "replace").strip().partition("\n")[0]
        raise BackupError(reason or f"{program} failed.")
    return result.stdout


@dataclass
class Backups:
    folder: Path
    cipher: Fernet
    url: str = field(repr=False)

    def create(self, now: datetime) -> Path:
        """Save the whole database in one encrypted file. A file with a backup's name is always complete."""
        content = self.cipher.encrypt(run_program("pg_dump", self.url, "--format=custom"))
        unfinished = self.folder / UNFINISHED
        unfinished.unlink(missing_ok=True)
        with open(unfinished, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
            # Without this, the check below would read the computer's memory and not the disk.
            os.posix_fadvise(output.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        if unfinished.read_bytes() != content:
            raise BackupError("The backup disk returned something else than what was written. Replace the disk.")
        return unfinished.rename(self.folder / f"al-safwa-{now.astimezone(AMMAN):%Y-%m-%d-%H%M%S}.backup")

    def delete_expired(self, now: datetime) -> int:
        """Delete the backups that reached the promised age. Files with other names are never touched."""
        limit = now.astimezone(AMMAN).date() - BACKUP
        expired = [
            path for path in self.folder.iterdir()
            if (name := NAME.fullmatch(path.name)) and date.fromisoformat(name[1]) <= limit
        ]
        for path in expired:
            path.unlink()
        return len(expired)

    def restore(self, path: Path) -> None:
        """Fill an empty database. One that already has tables is refused and stays as it is."""
        try:
            dump = self.cipher.decrypt(path.read_bytes())
        except InvalidToken:
            raise BackupError("The file is damaged, or it was saved with another key.") from None
        try:
            # In one transaction, so an error leaves nothing behind.
            run_program("pg_restore", self.url, "--single-transaction", content=dump)
        except BackupError as error:
            raise BackupError(f"Nothing was restored. The database must exist and be empty. {error}") from None


def main(argv: Sequence[str] | None = None, output: TextIO = stdout, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create", help="Delete the expired backups in BACKUP_DIR and save a new one.")
    commands.add_parser("restore", help="Fill the empty database in DATABASE_URL.").add_argument("file", type=Path)
    args = parser.parse_args(argv)
    now, folder = now or school_now(), os.getenv("BACKUP_DIR", "")

    def say(text: str) -> None:
        print(text, file=output)

    try:
        try:
            cipher = Fernet(read_key("BACKUP_KEY", DEFAULT_KEY_FILE))
        except ValueError:
            raise SecretKeyError("The backup key is not a valid Fernet key.") from None
        backups = Backups(Path(folder), cipher, database_url())
        if args.command == "restore":
            backups.restore(args.file)
            say("The backup was restored.")
            return 0
        if not folder or not backups.folder.is_dir():
            raise BackupError("The backup folder does not exist. Is the backup disk connected?")
        # The promised age counts even when no new backup can be saved, so this comes first.
        deleted = backups.delete_expired(now)
        saved = backups.create(now)
        say(f"Saved {saved.name} ({saved.stat().st_size / 1_000_000:.2f} MB). Deleted expired backups: {deleted}.")
        return 0
    except (BackupError, SecretKeyError) as error:
        say(str(error))
    except OSError as error:
        say(f"The backup disk or file could not be used: {error.strerror}.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
