"""Family invitation links: administration, joining, and confirming children by full name."""

import argparse
import hashlib
import os
import secrets
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from sys import stdout
from typing import Literal, TextIO

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session, sessionmaker

from .auth import AMMAN, NO_STORE, Auth, SignedInUser, mask_email
from .crypto import SecretKeyError, TokenCipher, load_cipher
from .db import make_engine, make_session_factory
from .models import AppUser, AuditEvent, Family, FamilyChild, FamilyMember, Section, Student, Term
from .names import NameIndex, father_names, load_name_index, normalize
from .student_list import section_order


EXTRA_ACCOUNTS = 2
MAX_FAILED_ATTEMPTS = 3
MAX_SEATS = 20
MAX_FOUND_STUDENTS = 20
MAX_FOUND_FATHERS = 20
DEFAULT_PUBLIC_URL = "http://localhost:8000"

InvitationStatus = Literal[
    "invalid",        # Unknown, replaced, or ended link. The reply never says which.
    "locked",         # Too many wrong names. Existing members keep their access.
    "accounts_full",  # The family has no free place for another account.
    "first_child",    # Nobody joined yet: the name of any child of the family is needed.
    "known_child",    # The name of a child already confirmed in the family is needed.
    "member",         # This account belongs to the family.
    "not_matched",    # The name was not accepted. The reply never says why.
    "seats_full",     # A member tried to add a child without a free seat.
]


class FamilyError(Exception):
    """An administrative action was refused. The message contains no names."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Invitation:
    status: InvitationStatus
    children: list[str] = field(default_factory=list, repr=False)
    seats_left: int = 0
    attempts_left: int | None = None


@dataclass(frozen=True)
class NewLink:
    family_id: int
    token: str = field(repr=False)


def family_link(link: NewLink) -> str:
    return f"{os.getenv('PUBLIC_URL', DEFAULT_PUBLIC_URL).rstrip('/')}/#invite={link.token}"


@dataclass(frozen=True)
class ChildInfo:
    student_id: int
    grade: str
    section: str
    name: str = field(repr=False)


@dataclass(frozen=True)
class FoundStudent(ChildInfo):
    family_id: int | None


@dataclass(frozen=True)
class FatherInfo:
    """Students whose father, grandfather, and family names are equal. They are probably siblings."""

    father: str = field(repr=False)
    # Another result has the same father and grandfather with a different family name.
    similar: bool
    children: list[FoundStudent] = field(repr=False)


@dataclass(frozen=True)
class MemberInfo:
    user_id: int
    email: str


@dataclass(frozen=True)
class FamilyInfo:
    family_id: int
    label: str | None = field(repr=False)
    seats: int
    account_limit: int
    locked: bool
    in_current_term: bool
    children: list[ChildInfo]
    members: list[MemberInfo]


@dataclass(frozen=True)
class CarryOver:
    families: int
    children: int
    families_to_review: list[int]


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def search_words(text: str) -> list[str]:
    """The typed words, or nothing when they are too short to search for."""
    words = [word for word in map(normalize, text.split()) if word]
    return words if sum(map(len, words)) > 1 else []


@dataclass
class Families:
    cipher: TokenCipher
    names: NameIndex
    sessions: sessionmaker[Session]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def running_term(self) -> tuple[ColumnElement[bool], ...]:
        """The conditions for access. It ends with the last day of the term."""
        return Term.is_current, Term.ends_on >= self.clock().astimezone(AMMAN).date()

    def open_term(self, session: Session) -> Term:
        term = session.scalar(select(Term).where(Term.is_current))
        if term is None or term.ends_on < self.clock().astimezone(AMMAN).date():
            raise FamilyError("no_term", "There is no current term, or it has ended. Set the term first.")
        return term

    # Joining. The family row stays locked, so limits hold when requests arrive together.

    def _invited_family(self, session: Session, token: str) -> Family | None:
        return session.scalar(
            select(Family).join(Term, Term.id == Family.term_id)
            .where(Family.link_hash == _hash(token), *self.running_term())
            .with_for_update(of=Family)
        )

    def _children(self, session: Session, family_id: int) -> list[Student]:
        return list(session.scalars(
            select(Student).join(FamilyChild, FamilyChild.student_id == Student.id)
            .where(FamilyChild.family_id == family_id)
            .order_by(FamilyChild.created_at, Student.id)
        ))

    def _count_members(self, session: Session, family_id: int) -> int:
        return session.scalar(
            select(func.count()).select_from(FamilyMember).where(FamilyMember.family_id == family_id)
        )

    def _state(self, session: Session, family: Family, user_id: int) -> Invitation:
        children = self._children(session, family.id)
        if session.get(FamilyMember, (family.id, user_id)) is not None:
            names = [self.cipher.decrypt(child.encrypted_name).value for child in children]
            return Invitation("member", names, max(family.seats - len(children), 0))
        if family.locked_at is not None:
            return Invitation("locked")
        if self._count_members(session, family.id) >= family.seats + EXTRA_ACCOUNTS:
            return Invitation("accounts_full")
        return Invitation("known_child" if children else "first_child")

    def invitation(self, token: str, user_id: int) -> Invitation:
        with self.sessions.begin() as session:
            family = self._invited_family(session, token)
            return self._state(session, family, user_id) if family else Invitation("invalid")

    def submit_name(self, token: str, user_id: int, name: str) -> Invitation:
        """Join the family, or add a child as a member, by typing a child's full name."""
        with self.sessions.begin() as session:
            family = self._invited_family(session, token)
            if family is None:
                return Invitation("invalid")
            state = self._state(session, family, user_id)
            if state.status in ("locked", "accounts_full"):
                return state
            if family.locked_at is not None:
                return Invitation("locked", state.children, state.seats_left)

            is_member = state.status == "member"
            name_hash = self.names.hash(name)
            if any(child.name_hash == name_hash for child in self._children(session, family.id)):
                if is_member:
                    return state  # Already confirmed. This does not clear earlier wrong names.
            elif state.status == "known_child":
                return self._failed(session, family, user_id, state)
            elif is_member and state.seats_left == 0:
                return Invitation("seats_full", state.children)
            else:
                student = self._free_student(session, family.term_id, name_hash)
                if student is None:
                    return self._failed(session, family, user_id, state)
                session.add(FamilyChild(family_id=family.id, student_id=student.id))
                self._audit(session, user_id, "confirm_child", family.id, student_id=student.id)
            if not is_member:
                session.add(FamilyMember(family_id=family.id, user_id=user_id))
                self._audit(session, user_id, "join_family", family.id)
            family.failed_attempts = 0
            session.flush()
            return self._state(session, family, user_id)

    def _free_student(self, session: Session, term_id: int, name_hash: str) -> Student | None:
        """The only student with this name, unless another family already has them."""
        students = session.scalars(
            select(Student).where(Student.term_id == term_id, Student.name_hash == name_hash)
            .with_for_update()
        ).all()
        if len(students) != 1:
            return None
        taken = session.scalar(select(FamilyChild).where(FamilyChild.student_id == students[0].id))
        return None if taken else students[0]

    def _failed(self, session: Session, family: Family, user_id: int, state: Invitation) -> Invitation:
        family.failed_attempts += 1
        left = MAX_FAILED_ATTEMPTS - family.failed_attempts
        if left > 0:
            return Invitation("not_matched", state.children, state.seats_left, left)
        family.locked_at = self.clock()
        self._audit(session, user_id, "lock_family", family.id)
        return Invitation("locked", state.children, state.seats_left)

    # Access

    def access(self, user_id: int) -> Select[tuple[Student, int]]:
        """The user's confirmed children in the running term, each with the ID of the family."""
        return (
            select(Student, FamilyChild.family_id)
            .join(FamilyChild, FamilyChild.student_id == Student.id)
            .join(Family, Family.id == FamilyChild.family_id)
            .join(FamilyMember, FamilyMember.family_id == Family.id)
            .join(Term, Term.id == Family.term_id)
            .where(FamilyMember.user_id == user_id, Student.term_id == Family.term_id, *self.running_term())
            .order_by(FamilyChild.created_at, Student.id)
        )

    def children_of(self, user_id: int) -> list[Student]:
        """The user's confirmed children. Read again on every request."""
        with self.sessions() as session:
            return list(session.scalars(self.access(user_id)))

    def child_names(self, user_id: int) -> dict[str, str]:
        return {
            str(student.id): self.cipher.decrypt(student.encrypted_name).value
            for student in self.children_of(user_id)
        }

    # Administration

    def _audit(self, session: Session, actor_id: int | None, action: str, family_id: int, **details) -> None:
        session.add(AuditEvent(
            actor_user_id=actor_id, action=action, details={"family_id": family_id, **details},
        ))

    def _family(self, session: Session, family_id: int) -> Family:
        family = session.get(Family, family_id, with_for_update=True)
        if family is None:
            raise FamilyError("no_family", f"No family with ID {family_id}.")
        return family

    def create(
        self, seats: int, label: str | None = None, actor_id: int | None = None,
        student_ids: Sequence[int] = (),
    ) -> NewLink:
        """Create a family, with the children the administrator already chose for it."""
        if not 1 <= seats <= MAX_SEATS:
            raise FamilyError("seats_range", f"Seats must be from 1 to {MAX_SEATS}.")
        chosen = sorted(set(student_ids))
        if len(chosen) > seats:
            raise FamilyError("seats_full", "There are more children than seats.")
        token = secrets.token_urlsafe(32)
        with self.sessions.begin() as session:
            term = self.open_term(session)
            students = session.scalars(
                select(Student).where(Student.id.in_(chosen), Student.term_id == term.id)
                .order_by(Student.id).with_for_update()
            ).all()
            if len(students) != len(chosen):
                raise FamilyError("no_student", "A chosen student is not in the current term.")
            if session.scalar(select(FamilyChild).where(FamilyChild.student_id.in_(chosen)).limit(1)):
                raise FamilyError("student_taken", "A chosen student is already in a family.")
            family = Family(
                term_id=term.id, seats=seats, link_hash=_hash(token),
                encrypted_label=self.cipher.encrypt(label.strip()) if label and label.strip() else None,
            )
            session.add(family)
            session.flush()
            self._audit(session, actor_id, "create_family", family.id, seats=seats)
            for student_id in chosen:
                session.add(FamilyChild(family_id=family.id, student_id=student_id))
                self._audit(session, actor_id, "link_child", family.id, student_id=student_id)
            return NewLink(family.id, token)

    def replace_link(self, family_id: int, actor_id: int | None = None) -> NewLink:
        """Make a new link. The old one stops working, and members keep their access."""
        token = secrets.token_urlsafe(32)
        with self.sessions.begin() as session:
            self._family(session, family_id).link_hash = _hash(token)
            self._audit(session, actor_id, "replace_family_link", family_id)
        return NewLink(family_id, token)

    def unlock(self, family_id: int, actor_id: int | None = None) -> None:
        with self.sessions.begin() as session:
            family = self._family(session, family_id)
            family.locked_at, family.failed_attempts = None, 0
            self._audit(session, actor_id, "unlock_family", family_id)

    def set_seats(self, family_id: int, seats: int, actor_id: int | None = None) -> None:
        if not 1 <= seats <= MAX_SEATS:
            raise FamilyError("seats_range", f"Seats must be from 1 to {MAX_SEATS}.")
        with self.sessions.begin() as session:
            family = self._family(session, family_id)
            if (
                seats < len(self._children(session, family_id))
                or seats + EXTRA_ACCOUNTS < self._count_members(session, family_id)
            ):
                raise FamilyError("seats_in_use", "The family already has more children or accounts than that allows.")
            family.seats = seats
            self._audit(session, actor_id, "set_family_seats", family_id, seats=seats)

    def remove_member(self, family_id: int, user_id: int, actor_id: int | None = None) -> None:
        with self.sessions.begin() as session:
            self._family(session, family_id)
            member = session.get(FamilyMember, (family_id, user_id))
            if member is None:
                raise FamilyError("no_member", "That account is not in this family.")
            session.delete(member)
            self._audit(session, actor_id, "remove_family_member", family_id, user_id=user_id)

    def find_students(self, name: str) -> list[tuple[int, str, str]]:
        """Student ID, grade, and section for a full name in the current term."""
        with self.sessions() as session:
            rows = session.execute(
                select(Student.id, Section.grade, Section.name)
                .join(Section, Section.id == Student.section_id)
                .where(Student.term_id == self.open_term(session).id,
                       Student.name_hash == self.names.hash(name))
                .order_by(Student.id)
            )
            return [tuple(row) for row in rows]

    def _current_students(self) -> list[FoundStudent]:
        """The stored hash finds only full names, so searches read the names of the whole term."""
        with self.sessions() as session:
            return [
                FoundStudent(
                    student.id, section.grade, section.name,
                    self.cipher.decrypt(student.encrypted_name).value, family_id,
                )
                for student, section, family_id in session.execute(
                    select(Student, Section, FamilyChild.family_id)
                    .join(Section, Section.id == Student.section_id)
                    .outerjoin(FamilyChild, FamilyChild.student_id == Student.id)
                    .where(Student.term_id == self.open_term(session).id)
                    .order_by(Student.id)
                )
            ]

    def search_fathers(self, text: str) -> list[FatherInfo]:
        """Group students by their father's full name, for the administrator to confirm as siblings."""
        words = search_words(text)
        groups: dict[tuple[str, ...], list[FoundStudent]] = defaultdict(list)
        for student in self._current_students() if words else []:
            names = father_names(student.name)
            plain = tuple(map(normalize, names))
            if len(names) > 1 and all(word in "".join(plain) for word in words):
                groups[plain].append(student)
        for children in groups.values():
            children.sort(key=lambda item: (section_order((item.grade, item.section)), normalize(item.name)))
        # The father's own name comes before the same name as a grandfather or family name.
        order = sorted(groups, key=lambda key: (not "".join(key).startswith(normalize(text)), key))
        same_two = Counter(key[:2] for key in groups)
        return [
            FatherInfo(" ".join(father_names(groups[key][0].name)), same_two[key[:2]] > 1, groups[key])
            for key in order[:MAX_FOUND_FATHERS]
        ]

    def search_students(self, text: str) -> list[FoundStudent]:
        """Current students whose name contains every typed word, for the administrator only."""
        words = search_words(text)
        found = [
            student for student in (self._current_students() if words else [])
            if all(word in normalize(student.name) for word in words)
        ]
        # A full name gives only its owners, not longer or similar names with the same words.
        found = [item for item in found if normalize(item.name) == normalize(text)] or found
        found.sort(key=lambda item: (normalize(item.name), item.student_id))
        return found[:MAX_FOUND_STUDENTS]

    def link_child(self, family_id: int, student_id: int, actor_id: int | None = None) -> None:
        """Link one student directly, for example when two students share a full name."""
        with self.sessions.begin() as session:
            family = self._family(session, family_id)
            student = session.get(Student, student_id, with_for_update=True)
            if student is None or student.term_id != family.term_id:
                raise FamilyError("no_student", f"No student with ID {student_id} in this family's term.")
            if session.scalar(select(FamilyChild).where(FamilyChild.student_id == student_id)):
                raise FamilyError("student_taken", "That student is already in a family.")
            if len(self._children(session, family_id)) >= family.seats:
                raise FamilyError("seats_full", "The family has no free seat.")
            session.add(FamilyChild(family_id=family_id, student_id=student_id))
            self._audit(session, actor_id, "link_child", family_id, student_id=student_id)

    def carry_over(self, actor_id: int | None = None) -> CarryOver:
        """Move families of earlier terms to the current term by exact full name.

        A family moves when at least one child matches. Children without a single free match
        are left out and their seats become free. The administrator reviews those families.
        """
        moved = carried = 0
        review = []
        with self.sessions.begin() as session:
            term = self.open_term(session)
            families = session.scalars(
                select(Family).where(Family.term_id != term.id).order_by(Family.id).with_for_update()
            ).all()
            for family in families:
                old = self._children(session, family.id)
                matches = [self._free_student(session, term.id, child.name_hash) for child in old]
                new_ids = {student.id for student in matches if student is not None}
                if len(new_ids) < len(old) or not old:
                    review.append(family.id)
                if not new_ids:
                    continue
                for child in old:
                    session.delete(session.get(FamilyChild, (family.id, child.id)))
                session.flush()
                session.add_all(FamilyChild(family_id=family.id, student_id=item) for item in sorted(new_ids))
                family.term_id = term.id
                session.flush()
                moved, carried = moved + 1, carried + len(new_ids)
                self._audit(session, actor_id, "carry_over_family", family.id, children=len(new_ids))
        return CarryOver(moved, carried, review)

    def remove_child(self, family_id: int, student_id: int, actor_id: int | None = None) -> None:
        """Undo a child confirmed by mistake. The seat becomes free."""
        with self.sessions.begin() as session:
            self._family(session, family_id)
            child = session.get(FamilyChild, (family_id, student_id))
            if child is None:
                raise FamilyError("no_student", "That student is not in this family.")
            session.delete(child)
            self._audit(session, actor_id, "remove_child", family_id, student_id=student_id)

    def overview(self) -> list[FamilyInfo]:
        """Every family for the administrator, with children's names and masked emails."""
        children: dict[int, list[ChildInfo]] = defaultdict(list)
        members: dict[int, list[MemberInfo]] = defaultdict(list)
        with self.sessions() as session:
            for family_id, student, section in session.execute(
                select(FamilyChild.family_id, Student, Section)
                .join(Student, Student.id == FamilyChild.student_id)
                .join(Section, Section.id == Student.section_id)
                .order_by(FamilyChild.created_at, Student.id)
            ):
                name = self.cipher.decrypt(student.encrypted_name).value
                children[family_id].append(ChildInfo(student.id, section.grade, section.name, name))
            for family_id, user in session.execute(
                select(FamilyMember.family_id, AppUser).join(AppUser, AppUser.id == FamilyMember.user_id)
                .order_by(FamilyMember.created_at, AppUser.id)
            ):
                email = mask_email(self.cipher.decrypt(user.encrypted_email).value)
                members[family_id].append(MemberInfo(user.id, email))
            return [
                FamilyInfo(
                    family.id,
                    self.cipher.decrypt(family.encrypted_label).value if family.encrypted_label else None,
                    family.seats, family.seats + EXTRA_ACCOUNTS, family.locked_at is not None,
                    term.is_current, children[family.id], members[family.id],
                )
                for family, term in session.execute(
                    select(Family, Term).join(Term, Term.id == Family.term_id).order_by(Family.id)
                )
            ]

    def describe(self) -> list[str]:
        """One line per family for the local command, without children's names."""
        return [
            f"{item.family_id}  {item.label or '-'}  children {len(item.children)}/{item.seats}"
            f"  accounts {len(item.members)}/{item.account_limit}  {'LOCKED' if item.locked else 'open'}"
            f"{'' if item.in_current_term else '  earlier term'}"
            f"  [{', '.join(f'{member.user_id}:{member.email}' for member in item.members)}]"
            for item in self.overview()
        ]


@dataclass(frozen=True)
class FamilyGrants(Mapping[str, Mapping[str, str]]):
    """Child ID to section ID for each user, read from the family records on every lookup."""

    families: Families

    def __getitem__(self, user_id: str) -> Mapping[str, str]:
        children = {str(student.id): str(student.section_id) for student in self.families.children_of(int(user_id))}
        if not children:
            raise KeyError(user_id)
        return children

    def __iter__(self) -> Iterator[str]:
        raise TypeError("Family grants are looked up for one user at a time.")

    def __len__(self) -> int:
        raise TypeError("Family grants are looked up for one user at a time.")

    def __bool__(self) -> bool:
        return True


class InvitationRequest(BaseModel):
    invite: str = Field(min_length=1, max_length=100)


class NameRequest(InvitationRequest):
    name: str = Field(min_length=1, max_length=200)


def family_router(families: Families, auth: Auth) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    # The link value travels in the request body, so it does not reach access logs.
    @router.post("/family/invitation")
    def invitation(
        body: InvitationRequest, response: Response, user: SignedInUser = Depends(auth.current_user),
    ) -> Invitation:
        response.headers.update(NO_STORE)
        return families.invitation(body.invite, user.user_id)

    @router.post("/family/name")
    def name(
        body: NameRequest, response: Response, user: SignedInUser = Depends(auth.current_user),
    ) -> Invitation:
        response.headers.update(NO_STORE)
        return families.submit_name(body.invite, user.user_id, body.name)

    return router


def families_for(auth: Auth | None) -> Families | None:
    """Family links need sign-in. The name lookup key must then be available."""
    return Families(auth.cipher, load_name_index(), auth.sessions) if auth is not None else None


def main(argv: Sequence[str] | None = None, output: TextIO = stdout, families: Families | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage family links. Runs on the server machine only.")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name: str, text: str, *numbers: str) -> argparse.ArgumentParser:
        added = commands.add_parser(name, help=text)
        for number in numbers:
            added.add_argument(number, type=int)
        return added

    command("list", "List families with counts, accounts, and lock state.")
    command("create", "Create a family and print its link once.", "seats").add_argument("--label")
    command("replace-link", "Print a new link and stop the old one.", "family_id")
    command("unlock", "Allow names again after three wrong attempts.", "family_id")
    command("seats", "Change the number of children.", "family_id", "seats")
    command("remove-member", "Remove one account from a family.", "family_id", "user_id")
    command("find-student", "Show the student IDs for a full name.").add_argument("name")
    command("link-child", "Link one student ID to a family.", "family_id", "student_id")
    command("carry-over", "Move families to the current term by exact full name.")
    args = parser.parse_args(argv)

    def say(text: str) -> None:
        print(text, file=output)

    def show(link: NewLink) -> None:
        say(f"Family {link.family_id}. This link is shown only once:")
        say(family_link(link))

    try:
        families = families or Families(load_cipher(), load_name_index(), make_session_factory(make_engine()))
        match args.command:
            case "list":
                for line in families.describe() or ["No families yet."]:
                    say(line)
            case "create":
                show(families.create(args.seats, args.label))
            case "replace-link":
                show(families.replace_link(args.family_id))
            case "unlock":
                families.unlock(args.family_id)
                say("The family link is unlocked.")
            case "seats":
                families.set_seats(args.family_id, args.seats)
                say(f"The family now has {args.seats} seats.")
            case "remove-member":
                families.remove_member(args.family_id, args.user_id)
                say("The account was removed. Replace the link too, or the account can join again.")
            case "find-student":
                students = families.find_students(args.name)
                for student_id, grade, section in students:
                    say(f"Student {student_id}: grade {grade}, section {section}")
                if not students:
                    say("No student in the current term has this full name.")
            case "link-child":
                families.link_child(args.family_id, args.student_id)
                say("The student was linked to the family.")
            case "carry-over":
                result = families.carry_over()
                say(f"Moved {result.families} families with {result.children} children to the current term.")
                if result.families_to_review:
                    say("Review these families: " + ", ".join(map(str, result.families_to_review)))
        return 0
    except (FamilyError, SecretKeyError) as error:
        say(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
