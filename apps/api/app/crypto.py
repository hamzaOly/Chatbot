"""Encrypt secrets and personal data before they are stored, and manage the local key files."""

import argparse
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


DEFAULT_KEY_FILE = Path.home() / ".config" / "al-safwa" / "reader-token.key"


class SecretKeyError(Exception):
    """The encryption key is missing, unreadable, invalid, or readable by others."""


class DecryptionError(Exception):
    """A stored value could not be decrypted with the current key."""


@dataclass(frozen=True)
class Secret:
    """A decrypted value that never appears in its text form."""

    value: str = field(repr=False)


class TokenCipher:
    def __init__(self, key: bytes | str) -> None:
        try:
            self._fernet = Fernet(key)
        except (ValueError, TypeError):
            raise SecretKeyError("The encryption key is not a valid Fernet key.") from None

    def __repr__(self) -> str:
        return "TokenCipher()"

    def encrypt(self, plaintext: str) -> bytes:
        if not plaintext:
            raise ValueError("Nothing to encrypt.")
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> Secret:
        try:
            return Secret(self._fernet.decrypt(ciphertext).decode("utf-8"))
        except (InvalidToken, TypeError, UnicodeDecodeError):
            raise DecryptionError("A stored secret could not be decrypted.") from None


def read_key(variable: str, default_file: Path) -> bytes:
    """Read a key from an environment variable, or else from an owner-only key file."""
    key = os.getenv(variable)
    if key:
        return key.encode("utf-8")

    path = Path(os.getenv(f"{variable}_FILE") or default_file).expanduser()
    try:
        mode = path.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise SecretKeyError("The key file must be readable only by its owner.")
        return path.read_bytes().strip()
    except OSError:
        raise SecretKeyError("The encryption key file could not be read.") from None


def load_cipher() -> TokenCipher:
    """Read the key from READER_TOKEN_KEY, or else from an owner-only key file."""
    return TokenCipher(read_key("READER_TOKEN_KEY", DEFAULT_KEY_FILE))


def generate_key_file(path: Path) -> None:
    """Create a new owner-only key file. An existing file is never replaced."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as output:
        output.write(Fernet.generate_key() + b"\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an owner-only key file.")
    parser.add_argument("command", choices=["generate-key"])
    parser.add_argument("--path", type=Path, default=DEFAULT_KEY_FILE)
    args = parser.parse_args()
    path = args.path.expanduser()
    try:
        generate_key_file(path)
    except FileExistsError:
        print(f"A key file already exists at {path}. It was left unchanged.")
        return 1
    print(f"Key file created at {path}. The key itself is not displayed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
