"""Read the published posts of the linked classes from Classroom and store them for the answers.

A class is found by the course in its stored link, so the class links file is also the mapping.
Courses that no link names are counted, and their posts are never requested.
"""

import argparse
import re
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from sys import stdout
from typing import Any, Literal, TextIO

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from .auth import AMMAN
from .classes import course_key
from .crypto import Secret, SecretKeyError, TokenCipher
from .google_oauth import OAuthError
from .models import ClassInvite, ClassPost, Term
from .reader_accounts import reader_linking_from_environment
from .sync_measure import (
    ACCOUNT_NUMBERS, FALLBACK_REASONS, POST_TYPES, ClassroomApi, ReadFailed, RequestStats, account_lines, listed,
    open_accounts, id_of, parse_time, record_run, request_line, text_of,
)


COURSE_FIELDS = "nextPageToken,courses(id,courseState,alternateLink)"
POST_FIELDS = "id,courseId,state,assigneeMode,alternateLink,creationTime,updateTime"
POST_LINK = "https://classroom.google.com/"
MAX_TITLE_LENGTH = 200
# A post for chosen students is not section-wide. An unknown mode is treated the same way.
WHOLE_CLASS = frozenset({None, "ASSIGNEE_MODE_UNSPECIFIED", "ALL_STUDENTS"})
TOPICS = ("homework", "lessons", "exams", "announcements")
WORD = re.compile(r"[^\W\d_]+")
# Words that sort posts. The Arabic ones are code points because repository files are in English.
HOMEWORK_WORDS = ("\u0648\u0627\u062c\u0628", "homework")
# Exam, test, and the English word "quiz" in Arabic letters.
EXAM_WORDS = (
    "\u0627\u0645\u062a\u062d\u0627\u0646", "\u0627\u062e\u062a\u0628\u0627\u0631", "\u0643\u0648\u064a\u0632",
)
# Whole words, because "for example" and "the latest" are not about exams.
ENGLISH_EXAM_WORDS = re.compile("(?<![a-z])(exams?|quiz(zes)?|tests?)(?![a-z])")
# Solution, solutions, and answers.
SOLUTION_WORDS = re.compile("(?:\u0627\u0644)?\u062d\u0644(?:\u0648\u0644)?|solutions?|answers?")
# Absence and absent, in Arabic with or without the article.
ABSENCE_WORDS = re.compile("(?:\u0627\u0644)?(?:\u063a\u064a\u0627\u0628|\u063a\u0627\u064a\u0628)|absen(?:t|ce)")
# The Arabic words for "names" and "reason".
NAMES, REASON = "\u0627\u0633\u0645\u0627\u0621", "\u0633\u0628\u0628"
# Why published posts are not stored.
LEFT_OUT = ("for_chosen_students", "attendance_lists")
TATWEEL = "\N{ARABIC TATWEEL}"
# Another read does not help a class that was archived or deleted, or that no linked account may open.
LASTING_REASONS = FALLBACK_REASONS | {"not_found"}
# A post from the last minutes before a read can be missing from it, because clocks and lists lag.
READ_LAG = timedelta(minutes=5)


class SyncError(Exception):
    """Nothing was read. The message contains no class names."""


@dataclass(frozen=True)
class Post:
    kind: str
    post_id: str
    topic: str
    title: str | None = field(repr=False)
    link: str | None = field(repr=False)
    created_at: datetime
    updated_at: datetime | None


def _plain(text: str, form: Literal["NFKC", "NFKD"]) -> str:
    """The text without vowel marks and stretching. In NFKD a hamza on a letter is a mark too."""
    return "".join(
        character for character in unicodedata.normalize(form, text)
        if unicodedata.category(character) != "Mn" and character != TATWEEL
    ).casefold()


def topic_of(kind: str, text: str) -> str:
    """Coursework is homework. The words of the other posts decide their topic."""
    if kind == "coursework":
        return "homework"
    homework = any(word in _plain(text, "NFKC") for word in HOMEWORK_WORDS)
    if kind == "material":
        # Teachers publish some homework as a material, and also the solutions of homework.
        solved = any(SOLUTION_WORDS.fullmatch(word) for word in WORD.findall(_plain(text, "NFKD")))
        return "homework" if homework and not solved else "lessons"
    if homework:
        return "homework"
    # Teachers often write the exam words with a hamza that does not belong there.
    plain = _plain(text, "NFKD")
    if any(word in plain for word in EXAM_WORDS) or ENGLISH_EXAM_WORDS.search(plain):
        return "exams"
    return "announcements"


def is_about_absent_pupils(text: str) -> bool:
    """Whether an announcement lists absent pupils or asks why they were absent. Its first words decide."""
    words = WORD.findall(_plain(text, "NFKD"))[:7]
    place = next((number for number, word in enumerate(words) if ABSENCE_WORDS.match(word)), None)
    return place is not None and (place == 0 or words[0] == NAMES or words[place - 1] == REASON)


def short_title(text: str) -> str | None:
    """One line. A long announcement is cut, because the link shows all of it."""
    line = " ".join(text.replace("\0", " ").split())
    if len(line) > MAX_TITLE_LENGTH:
        line = line[:MAX_TITLE_LENGTH - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}"
    return line or None


def read_posts(api: ClassroomApi, course_id: str) -> tuple[list[Post], Counter[str]]:
    """The course's posts for the whole class, and the number of posts left out by reason."""
    posts: dict[tuple[str, str], Post] = {}
    left_out: Counter[str] = Counter()
    for post_type in POST_TYPES:
        body = "text" if post_type.kind == "announcement" else "title"
        params = {
            post_type.state_parameter: ["PUBLISHED"],
            "fields": f"nextPageToken,{post_type.result_key}({POST_FIELDS},{body})",
        }
        for item in api.items(f"courses/{course_id}/{post_type.path}", params, post_type.result_key):
            post_id, created = id_of(item), parse_time(item.get("creationTime"))
            if item.get("courseId", course_id) != course_id or created is None:
                raise ReadFailed("invalid")
            if item.get("state") != "PUBLISHED":
                continue
            if item.get("assigneeMode") not in WHOLE_CLASS:
                left_out["for_chosen_students"] += 1
                continue
            text, link = text_of(item, body) or "", text_of(item, "alternateLink") or ""
            if post_type.kind == "announcement" and is_about_absent_pupils(text):
                left_out["attendance_lists"] += 1  # It names children to every family of the class.
                continue
            posts[post_type.kind, post_id] = Post(
                post_type.kind, post_id, topic_of(post_type.kind, text), short_title(text),
                link if link.startswith(POST_LINK) else None, created, parse_time(item.get("updateTime")),
            )
    return list(posts.values()), left_out


@dataclass
class PostSync:
    """One read of every linked class. A class that cannot be read keeps its stored posts."""

    access_token: Callable[[int], Secret]
    sessions: sessionmaker[Session]
    cipher: TokenCipher
    transport: httpx.BaseTransport | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(UTC)

    def linked_classes(self) -> dict[str, list[int]]:
        """Class IDs of the running term by the course in their link. Two sections may share a course."""
        linked = defaultdict(list)
        with self.sessions() as session:
            for class_id, encrypted_link in session.execute(
                select(ClassInvite.id, ClassInvite.encrypted_link).join(Term, Term.id == ClassInvite.term_id)
                .where(Term.is_current, Term.ends_on >= self.now().astimezone(AMMAN).date())
                .order_by(ClassInvite.id)
            ):
                linked[course_key(self.cipher.decrypt(encrypted_link).value)].append(class_id)
        return linked

    def run(self, numbers: Sequence[int]) -> tuple[str, dict[str, Any]]:
        started = self.clock()
        stats = RequestStats()
        linked = self.linked_classes()
        topics: Counter[str] = Counter()
        left_out: Counter[str] = Counter()
        unread: dict[int, str] = {}
        with open_accounts(
            numbers, self.access_token, stats, transport=self.transport, sleep=self.sleep, clock=self.clock,
            fields=COURSE_FIELDS,
        ) as opened:
            readers = opened.readers()
            courses = {
                course_key(listing.links[course_id]): course_id
                for listing in opened.listings.values() for course_id in listing.links
                if course_id in readers and listing.links[course_id]
            }
            for key, class_ids in linked.items():
                course_id = courses.get(key)
                if course_id is None:
                    unread.update(dict.fromkeys(class_ids, "not_found"))
                    continue
                read_at = self.now()
                try:
                    posts, skipped = opened.read(
                        readers[course_id], lambda number: read_posts(opened.apis[number], course_id))
                except ReadFailed as error:
                    unread.update(dict.fromkeys(class_ids, error.reason))
                    continue
                left_out.update(skipped)
                for class_id in class_ids:
                    if self.store(class_id, key, read_at, posts):
                        topics.update(post.topic for post in posts)
                    else:
                        unread[class_id] = "changed"

        total = sum(map(len, linked.values()))
        if not opened.listings:
            status = "failed"
        elif len(opened.listings) < len(numbers) or unread:
            status = "partial"
        else:
            status = "succeeded"
        return status, {
            "accounts": opened.report,
            "classes": {
                "read": total - len(unread), "unread": len(unread),
                "unread_by_reason": dict(sorted(Counter(unread.values()).items())),
            },
            "courses": {"unlinked": len(readers.keys() - {courses[key] for key in linked if key in courses})},
            "posts": {
                **{topic: topics[topic] for topic in TOPICS}, **{reason: left_out[reason] for reason in LEFT_OUT},
            },
            "seconds": round(self.clock() - started, 2),
            "requests": stats.counts(),
        }

    def publication_time(self, post: Post, previous_read: datetime | None, now: datetime) -> datetime:
        """When families could first see a post that is not stored yet.

        Google gives the time a post was created, which for a draft is before its publication. A
        post that the previous read did not find was published after that read.
        """
        if previous_read is None or post.created_at >= previous_read - READ_LAG:
            return post.created_at
        if post.updated_at is not None and post.updated_at >= previous_read - READ_LAG:
            return post.updated_at
        return now

    def store(self, class_id: int, key: str, read_at: datetime, posts: Sequence[Post]) -> bool:
        """Replace one class's posts. False when its link changed or it was removed during the read."""
        with self.sessions.begin() as session:
            invite = session.get(ClassInvite, class_id, with_for_update=True)
            if invite is None or course_key(self.cipher.decrypt(invite.encrypted_link).value) != key:
                return False
            if invite.read_at is not None and invite.read_at >= read_at:
                return True  # Another read that started later has already stored its posts.
            known = {
                (kind, post_id): published_at
                for kind, post_id, published_at in session.execute(
                    select(ClassPost.kind, ClassPost.post_id, ClassPost.published_at)
                    .where(ClassPost.class_invite_id == class_id)
                )
            }
            session.execute(delete(ClassPost).where(ClassPost.class_invite_id == class_id))
            session.add_all(
                ClassPost(
                    class_invite_id=class_id, kind=post.kind, post_id=post.post_id, topic=post.topic,
                    title=post.title, link=post.link,
                    published_at=known.get((post.kind, post.post_id))
                    or self.publication_time(post, invite.read_at, read_at),
                )
                for post in posts
            )
            invite.read_at = read_at
        return True


def report_lines(status: str, counts: dict[str, Any]) -> list[str]:
    """Counts and durations only. Class names, titles, and links are never printed."""
    classes, posts = counts["classes"], counts["posts"]
    reasons = f" ({listed(classes['unread_by_reason'])})" if classes["unread"] else ""
    return [
        f"Run status: {status}",
        *account_lines(counts["accounts"]),
        f"Linked classes: {classes['read']} read, {classes['unread']} not read{reasons}",
        f"Active courses without a class link, not read: {counts['courses']['unlinked']}",
        f"Stored posts: {posts['homework']} homework, {posts['lessons']} lessons,"
        f" {posts['exams']} announcements about exams, {posts['announcements']} other announcements",
        f"Posts for chosen students only, not stored: {posts['for_chosen_students']}",
        f"Attendance lists and questions about absences, not stored: {posts['attendance_lists']}",
        f"Duration: {counts['seconds']} s",
        request_line(counts["requests"]),
    ]


def exit_code(status: str, counts: dict[str, Any]) -> int:
    """0 when every linked class was read, 3 when another attempt cannot read the others, and 1 when it may."""
    if status == "succeeded":
        return 0
    classes = counts["classes"]
    answered = all(account["status"] == "read" for account in counts["accounts"].values())
    # When no class at all can be read, the links or the accounts are wrong, and somebody has to know.
    return 3 if classes["read"] and answered and classes["unread_by_reason"].keys() <= LASTING_REASONS else 1


def run_sync(sync: PostSync, numbers: Sequence[int], output: TextIO) -> int:
    if not sync.linked_classes():
        raise SyncError("There are no class links in a running term. Nothing was read.")
    run_id, status, counts = record_run(sync.sessions, "posts", lambda: sync.run(numbers))
    for line in (f"sync_run {run_id}", *report_lines(status, counts)):
        print(line, file=output)
    return exit_code(status, counts)


def main(argv: Sequence[str] | None = None, output: TextIO = stdout) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    try:
        linking = reader_linking_from_environment()
        if linking is None:
            raise SyncError("Set ADMIN_SETUP_KEY to read the linked reader accounts.")
        return run_sync(PostSync(linking.access_token, linking.sessions, linking.cipher), ACCOUNT_NUMBERS, output)
    except (SyncError, OAuthError, SecretKeyError) as error:
        print(str(error), file=output)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
