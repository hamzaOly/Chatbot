"""Compare names and emails despite common spelling differences, without storing them readable."""

import hashlib
import hmac
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .crypto import SecretKeyError, read_key


DEFAULT_NAME_KEY_FILE = Path.home() / ".config" / "al-safwa" / "name-lookup.key"
MINIMUM_NAME_PARTS = 4
MINIMUM_KEY_LENGTH = 32

# Letters that people and keyboards interchange. Hamza and vowel marks are handled as marks.
LETTER_VARIANTS = str.maketrans({
    "\N{ARABIC LETTER TEH MARBUTA}": "\N{ARABIC LETTER HEH}",
    "\N{ARABIC LETTER ALEF MAKSURA}": "\N{ARABIC LETTER YEH}",
    "\N{ARABIC LETTER FARSI YEH}": "\N{ARABIC LETTER YEH}",
    "\N{ARABIC LETTER KEHEH}": "\N{ARABIC LETTER KAF}",
    "\N{ARABIC LETTER ALEF WASLA}": "\N{ARABIC LETTER ALEF}",
    "\N{ARABIC TATWEEL}": None,
})


def normalize(text: str) -> str:
    """Drop spaces, marks, and punctuation, and unify letter variants. Every letter still counts."""
    plain = unicodedata.normalize("NFKD", text).translate(LETTER_VARIANTS).casefold()
    return "".join(character for character in plain if character.isalnum())


# The school names the same section with a Latin letter in Classroom and may use the Arabic one in its lists.
SECTION_LETTERS = {
    "a": "\N{ARABIC LETTER ALEF}",
    "b": "\N{ARABIC LETTER BEH}",
    "c": "\N{ARABIC LETTER JEEM}",
    "d": "\N{ARABIC LETTER DAL}",
    "e": "\N{ARABIC LETTER HEH}",
}


def normalize_section(text: str) -> str:
    """One form for a section's name, whichever alphabet its letter is from."""
    plain = normalize(text)
    return SECTION_LETTERS.get(plain, plain)


def name_parts(text: str) -> list[str]:
    return [part for part in text.split() if normalize(part)]


# First and last words of names written in two words, as in Abd Allah and Nur al-Din.
JOINS_NEXT = frozenset({"\N{ARABIC LETTER AIN}\N{ARABIC LETTER BEH}\N{ARABIC LETTER DAL}",
                        "\N{ARABIC LETTER ALEF}\N{ARABIC LETTER BEH}\N{ARABIC LETTER WAW}"})
JOINS_PREVIOUS = frozenset({
    "\N{ARABIC LETTER ALEF}\N{ARABIC LETTER LAM}\N{ARABIC LETTER LAM}\N{ARABIC LETTER HEH}",
    "\N{ARABIC LETTER ALEF}\N{ARABIC LETTER LAM}\N{ARABIC LETTER DAL}\N{ARABIC LETTER YEH}\N{ARABIC LETTER NOON}",
})


def father_names(full_name: str) -> list[str]:
    """The names after the student's own: father, grandfather, and family."""
    names: list[str] = []
    joins = False
    for part in name_parts(full_name):
        plain = normalize(part)
        if names and (joins or plain in JOINS_PREVIOUS):
            names[-1] += f" {part}"
        else:
            names.append(part)
        joins = plain in JOINS_NEXT
    return names[1:]


def email_key(email: str) -> str:
    """One form for all spellings of an address. Gmail ignores dots and everything after a plus sign."""
    local, _, domain = email.strip().casefold().rpartition("@")
    if domain in ("gmail.com", "googlemail.com"):
        local, domain = local.partition("+")[0].replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def is_plausible_name(text: str) -> bool:
    """Letters, marks, and simple separators only. This keeps numbers out of the name column."""
    return all(
        unicodedata.category(character)[0] in "LM" or character in " -'."
        for character in unicodedata.normalize("NFKD", text)
    )


@dataclass(frozen=True)
class NameIndex:
    """Turns a name or an email into a keyed hash. Without the key, a guess cannot be tested."""

    key: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if len(self.key) < MINIMUM_KEY_LENGTH:
            raise SecretKeyError("The name lookup key is too short.")

    def _digest(self, value: str) -> str:
        return hmac.new(self.key, value.encode("utf-8"), hashlib.sha256).hexdigest()

    def hash(self, name: str) -> str:
        return self._digest(normalize(name))

    def email_hash(self, email: str) -> str:
        """Never equal to a name's hash, because a normalized name has no @."""
        return self._digest(email_key(email))


def load_name_index() -> NameIndex:
    return NameIndex(read_key("NAME_LOOKUP_KEY", DEFAULT_NAME_KEY_FILE))
