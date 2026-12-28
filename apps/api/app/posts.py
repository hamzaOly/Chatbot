"""Answer homework and lesson questions from the stored Classroom posts."""

from collections import defaultdict
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from operator import attrgetter

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .families import Families
from .homework import (
    AMMAN, ONE_DAY, HomeworkAnswer, HomeworkItem, Topic, is_school_day, summary_day, summary_window, week_summary,
)
from .models import ClassInvite, ClassPost, Holiday, SyncRun, Term


# Announcements are neither lessons nor homework, so every answer lists them apart.
ANNOUNCED = ("exams", "announcements")
# "All subjects" in both languages, as a normalized subject name. A kindergarten section has one class
# for everything, so this name does not tell what a post is about, and answers leave it out.
ALL_SUBJECTS = frozenset({"\u062c\u0645\u064a\u0639\u0627\u0644\u0645\u0648\u0627\u062f", "allsubjects"})
# The approved read times in school time. They apply every day, because teachers also publish on days off.
READ_TIMES = (time(8, 30), time(14, 30), time(18, 5))
# A full read took eight minutes (V-20). A slower one with retries is not reported as missing at once.
READ_GRACE = timedelta(minutes=30)


def last_due_read(now: datetime) -> datetime:
    """The latest scheduled read that should have finished by now."""
    latest = now.astimezone(AMMAN) - READ_GRACE
    return max(
        due for day in (latest.date() - ONE_DAY, latest.date()) for at in READ_TIMES
        if (due := datetime.combine(day, at, AMMAN)) <= latest
    )


def term_holidays(session: Session) -> dict[date, str]:
    """Every day of the current term's holidays, with the holiday's name."""
    holidays = session.scalars(
        select(Holiday).join(Term, Term.id == Holiday.term_id).where(Term.is_current)
        .order_by(Holiday.starts_on, Holiday.id)
    )
    return {
        item.starts_on + timedelta(days=number): item.name
        for item in holidays for number in range((item.ends_on - item.starts_on).days + 1)
    }


def section_classes(session: Session, section_id: int) -> Sequence[ClassInvite]:
    """The section's classes in the current term, in the order that families see."""
    return session.scalars(
        select(ClassInvite).join(Term, Term.id == ClassInvite.term_id)
        .where(Term.is_current, ClassInvite.section_id == section_id)
        .order_by(ClassInvite.position, ClassInvite.id)
    ).all()


def published_posts(
    session: Session, classes: Iterable[ClassInvite], topics: Iterable[str],
    start: datetime, end: datetime, now: datetime,
) -> Sequence[ClassPost]:
    """The posts of the classes in a half-open period, by class and then by time."""
    return session.scalars(
        select(ClassPost).join(ClassInvite, ClassInvite.id == ClassPost.class_invite_id)
        .where(
            ClassInvite.id.in_([item.id for item in classes]), ClassPost.topic.in_(topics),
            ClassPost.published_at >= start, ClassPost.published_at < end, ClassPost.published_at <= now,
        )
        .order_by(ClassInvite.position, ClassInvite.id, ClassPost.published_at, ClassPost.kind, ClassPost.post_id)
    ).all()


def list_posts(
    classes: Iterable[ClassInvite], posts: Iterable[ClassPost], until: date, holidays: Container[date],
) -> defaultdict[str, list[HomeworkItem]]:
    """The posts by topic, each with its subjects and the school day whose summary has it."""
    subjects = {item.id: [] if item.subject_key in ALL_SUBJECTS else [item.subject] for item in classes}
    listed: defaultdict[str, list[HomeworkItem]] = defaultdict(list)
    announced: dict[tuple[str, date], HomeworkItem] = {}
    for post in posts:
        about, published_at = subjects[post.class_invite_id], post.published_at.astimezone(AMMAN)
        item = HomeworkItem(
            post.title, post.link, published_at.date(), summary_day(published_at, until, holidays), list(about),
        )
        if post.kind == "announcement" and post.title:
            # The school publishes some announcements in every class. Each is listed once, with all its subjects.
            # Versions of a long one can differ after the part that a title shows, so the titles are compared.
            known = announced.setdefault((post.title, item.published_on), item)
            if known is not item:
                known.subjects.extend(name for name in about if name not in known.subjects)
                continue
        listed[post.topic].append(item)
    return listed


def newest_first(listed: dict[str, list[HomeworkItem]]) -> None:
    """A week can be long, so its newest posts come first. One day keeps the order of its subjects."""
    for topic, items in listed.items():
        items.sort(key=attrgetter("published_on" if topic in ANNOUNCED else "summary_date"), reverse=True)


@dataclass(frozen=True)
class StoredPosts:
    """Answers for one topic from the posts of a section's classes in the current term.

    A class counts as checked only if its posts were read after the latest scheduled read. Other
    classes are named in the answer, so a missing read never looks like a day without homework.
    """

    families: Families
    topic: Topic

    def answer_for(self, section_id: str, whole_week: bool = False) -> HomeworkAnswer:
        """The current day's summary, or the week's. A day without school always shows the week's."""
        now = self.families.clock().astimezone(AMMAN)
        needed = last_due_read(now)
        week = None
        with self.families.sessions() as session:
            holidays = term_holidays(session)
            day, start, end = summary_window(now, holidays)
            if whole_week or not is_school_day(day, holidays):
                week, start = week_summary(day, holidays)
            # The classes are read before their posts, so posts are never older than read_at says.
            classes = section_classes(session, int(section_id))
            posts = published_posts(session, classes, (self.topic, *ANNOUNCED), start, end, now)
        listed = list_posts(classes, posts, day, holidays)
        if week is not None:
            newest_first(listed)
        items = listed[self.topic]
        period = f"for {day}" if week is None else f"from {week.first} to {day}"
        checked = [item.read_at for item in classes if item.read_at is not None and item.read_at >= needed]
        unchecked = [item.subject for item in classes if item.read_at is None or item.read_at < needed]
        if not classes:
            status, message = "no_classes", "No classes are linked to this section."
        elif items:
            status, message = "found", f"Published {self.topic} {period}."
        elif not unchecked:
            status, message = "empty", f"No published {self.topic} {period}."
        elif checked:
            status, message = "partial", f"No published {self.topic} {period} in the checked subjects."
        else:
            status, message = "unverified", f"{self.topic.capitalize()} could not be verified."
        return HomeworkAnswer(
            status, message, items, day, unchecked, min(checked, default=None),
            exams=listed["exams"], announcements=listed["announcements"], week=week, holiday=holidays.get(day),
        )


@dataclass(frozen=True)
class LastRead:
    """The latest finished read of Classroom posts, for the administrator."""

    finished_at: datetime
    status: str
    failed_accounts: list[int]
    # Active courses of the linked accounts that no stored class link names.
    unlinked_courses: int


def last_read(sessions: sessionmaker[Session]) -> LastRead | None:
    with sessions() as session:
        run = session.scalar(
            select(SyncRun).where(SyncRun.kind == "posts", SyncRun.finished_at.is_not(None))
            .order_by(SyncRun.id.desc()).limit(1)
        )
    if run is None:
        return None
    # An interrupted read has no counts.
    accounts, courses = run.counts.get("accounts", {}), run.counts.get("courses", {})
    return LastRead(
        run.finished_at, run.status,
        sorted(int(number) for number, account in accounts.items() if account["status"] != "read"),
        courses.get("unlinked", 0),
    )
