import unittest

from app.crypto import SecretKeyError
from app.names import NameIndex, father_names, is_plausible_name, name_parts, normalize, normalize_section

LETTERS = {
    "a": "ALEF", "A": "ALEF WITH HAMZA ABOVE", "I": "ALEF WITH HAMZA BELOW", "~": "ALEF WITH MADDA ABOVE",
    "b": "BEH", "d": "DAL", "h": "HEH", "H": "HAH", "l": "LAM", "m": "MEEM", "r": "REH", "s": "SEEN",
    "t": "TEH", "T": "TEH MARBUTA", "f": "FEH", "S": "SAD", "y": "YEH", "Y": "ALEF MAKSURA", "e": "AIN",
    "'": "HAMZA", "n": "NOON", "k": "KAF", "x": "TAH", "w": "WAW", "j": "JEEM", "K": "KHAH", "z": "ZAIN", "g": "GHAIN",
}


def arabic(text):
    """Spell a synthetic Arabic name with one Latin symbol per letter, as repository files are English."""
    import unicodedata
    return "".join(
        unicodedata.lookup(f"ARABIC LETTER {LETTERS[symbol]}") if symbol in LETTERS else symbol for symbol in text
    )


class NameTests(unittest.TestCase):
    def setUp(self):
        self.index = NameIndex(b"k" * 32)

    def same(self, first, second):
        return self.index.hash(arabic(first)) == self.index.hash(arabic(second))

    def test_common_spelling_variants_match(self):
        base = "sarT AHmd ebd allh mSxfY"
        for variant in (
            "sarh AHmd ebd allh mSxfY", "sarT aHmd ebd allh mSxfY", "sarT AHmd ebdallh mSxfY",
            "  sarT   AHmd ebd allh  mSxfy ", "sarT IHmd ebd allh mSxfY",
            "sa\N{ARABIC FATHA}rT AHmd ebd allh mSxfY", "sa\N{ARABIC TATWEEL}rT AHmd ebd allh mSxfY",
            "sarT\N{ZERO WIDTH NON-JOINER} AHmd ebd allh mSxfY",
        ):
            with self.subTest(variant):
                self.assertTrue(self.same(base, variant))
        self.assertTrue(self.same("~dm", "adm"))

    def test_a_missing_or_different_part_does_not_match(self):
        base = "sarT AHmd ebd allh mSxfY"
        for other in ("sarT AHmd ebd allh", "sarT mHmd ebd allh mSxfY", "smrT AHmd ebd allh mSxfY",
                      "AHmd sarT ebd allh mSxfY"):
            with self.subTest(other):
                self.assertFalse(self.same(base, other))

    def test_parts_and_allowed_characters(self):
        self.assertEqual(len(name_parts("Maya  Omar - Sami Fake")), 4)
        self.assertTrue(is_plausible_name(arabic("sarT AHmd")))
        self.assertTrue(is_plausible_name("Maya Al-Fake"))
        for text in ("Maya 0790000000", "Maya <b>", "=Maya", "maya@example.test"):
            self.assertFalse(is_plausible_name(text), text)

    def test_a_section_letter_is_the_same_in_both_alphabets(self):
        for latin, letter in zip("ABCDE", "Abjdh", strict=True):
            with self.subTest(latin):
                self.assertEqual(normalize_section(f" {latin.lower()} "), normalize_section(arabic(letter)))
        self.assertEqual(len({normalize_section(letter) for letter in "ABCDEFG"}), 7)
        # Only a section's single letter is translated. Longer names and people's names keep theirs.
        self.assertEqual((normalize_section("Bee"), normalize("B")), ("bee", "b"))

    def test_father_names_keep_two_word_names_together(self):
        for name, expected in (
            ("sarT AHmd slym mSxfY", ["AHmd", "slym", "mSxfY"]),
            ("sarT ebd allh slym mSxfY", ["ebd allh", "slym", "mSxfY"]),
            ("ebd allh AHmd slym mSxfY", ["AHmd", "slym", "mSxfY"]),
            ("sarT nwr aldyn abw smyr mSxfY", ["nwr aldyn", "abw smyr", "mSxfY"]),
        ):
            with self.subTest(name):
                self.assertEqual(father_names(arabic(name)), [arabic(part) for part in expected])

    def test_only_spellings_of_the_same_email_address_match(self):
        for first, second, same in (
            (" Teacher@Example.test ", "teacher@example.test", True),
            ("Fake.Teacher+school@GMAIL.com", "faketeacher@googlemail.com", True),
            # Only Gmail is known to ignore dots and what follows a plus sign.
            ("fake.teacher@example.test", "faketeacher@example.test", False),
            ("teacher+school@example.test", "teacher@example.test", False),
            ("teacher@gmail.com", "teacher@example.test", False),
            ("teacher@gmail.com", "teacher@gmail.com.example.test", False),
        ):
            with self.subTest(first=first, second=second):
                self.assertEqual(self.index.email_hash(first) == self.index.email_hash(second), same)

    def test_the_hash_depends_on_the_key_and_hides_both(self):
        other = NameIndex(b"o" * 32)
        self.assertNotEqual(self.index.hash("Maya"), other.hash("Maya"))
        self.assertNotIn("kkkk", repr(self.index))
        self.assertEqual(normalize("MAYA"), "maya")
        with self.assertRaises(SecretKeyError):
            NameIndex(b"short")
