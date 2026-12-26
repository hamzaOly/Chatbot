import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cryptography.fernet import Fernet

from app import crypto
from app.crypto import DecryptionError, SecretKeyError, TokenCipher, generate_key_file, load_cipher


TOKEN = "fake-refresh-token"


class TokenCipherTests(unittest.TestCase):
    def test_round_trip_uses_a_new_ciphertext_each_time(self):
        cipher = TokenCipher(Fernet.generate_key())
        first, second = cipher.encrypt(TOKEN), cipher.encrypt(TOKEN)
        self.assertNotEqual(first, second)
        self.assertNotIn(TOKEN.encode(), first)
        self.assertEqual(cipher.decrypt(first).value, TOKEN)

    def test_wrong_key_or_damaged_value_cannot_be_decrypted(self):
        ciphertext = TokenCipher(Fernet.generate_key()).encrypt(TOKEN)
        other = TokenCipher(Fernet.generate_key())
        for value in (ciphertext, ciphertext[:-4], b"not-a-token"):
            with self.subTest(value=value[:10]):
                with self.assertRaisesRegex(DecryptionError, r"^A stored secret could not be decrypted\.$"):
                    other.decrypt(value)

    def test_invalid_key_and_empty_value_are_rejected(self):
        with self.assertRaises(SecretKeyError):
            TokenCipher("short")
        with self.assertRaises(ValueError):
            TokenCipher(Fernet.generate_key()).encrypt("")

    def test_secrets_and_keys_never_appear_in_text_form(self):
        key = Fernet.generate_key()
        cipher = TokenCipher(key)
        secret = cipher.decrypt(cipher.encrypt(TOKEN))
        for text in (repr(secret), str(secret), f"{secret}", repr(cipher), str(cipher)):
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(key.decode(), text)


class KeyFileTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "keys" / "reader-token.key"
        environment = {key: value for key, value in os.environ.items() if not key.startswith("READER_TOKEN_KEY")}
        environment["READER_TOKEN_KEY_FILE"] = str(self.path)
        self.enterContext(patch.dict(os.environ, environment, clear=True))

    def test_generated_file_is_owner_only_and_never_replaced(self):
        generate_key_file(self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.parent.stat().st_mode & 0o777, 0o700)
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            generate_key_file(self.path)
        self.assertEqual(self.path.read_bytes(), original)

    def test_cli_does_not_print_the_key(self):
        output = StringIO()
        with patch("sys.argv", ["crypto", "generate-key", "--path", str(self.path)]), redirect_stdout(output):
            self.assertEqual(crypto.main(), 0)
        self.assertNotIn(self.path.read_text().strip(), output.getvalue())
        self.assertIn("not displayed", output.getvalue())

    def test_load_cipher_reads_an_owner_only_file(self):
        generate_key_file(self.path)
        cipher = load_cipher()
        self.assertEqual(cipher.decrypt(cipher.encrypt(TOKEN)).value, TOKEN)

    def test_load_cipher_rejects_a_file_others_can_read(self):
        generate_key_file(self.path)
        self.path.chmod(0o644)
        with self.assertRaisesRegex(SecretKeyError, "only by its owner"):
            load_cipher()

    def test_load_cipher_reports_a_missing_file_without_details(self):
        with self.assertRaisesRegex(SecretKeyError, r"^The encryption key file could not be read\.$"):
            load_cipher()

    def test_environment_key_takes_precedence(self):
        key = Fernet.generate_key().decode()
        with patch.dict(os.environ, {"READER_TOKEN_KEY": key}):
            ciphertext = load_cipher().encrypt(TOKEN)
        self.assertEqual(TokenCipher(key).decrypt(ciphertext).value, TOKEN)
