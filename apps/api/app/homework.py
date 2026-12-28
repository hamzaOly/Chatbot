"""Build section-scoped homework and lesson answers from a local source of posts."""

from collections.abc import Callable, Container, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo


AMMAN = ZoneInfo("Asia/Amman")
SCHOOL_DAYS = {6, 0, 1, 2, 3}  # Sunday through Thursday
ONE_DAY = timedelta(days=1)
Topic = Literal["homework", "lessons"]


class HomeworkReadError(Exception):
    """The source could not return a complete homework result."""


@dataclass(frozen=True)
class HomeworkAssignment:
    section_id: str
    title: str
    source_link: str
    published_at: datetime | None


@dataclass(frozen=True)
class HomeworkItem:
    # A post may have only attachments, and only links to Classroom are kept.
    title: str | None
    source_link: str | None
    published_on: date
    # The school day whose summary has the post. A post after the last school day keeps its own day.
    summary_date: date
    # An announcement can be published for several subjects. Empty when the class covers every subject.
    subjects: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Week:
    """The days that a week's summary covers. The posts of days off after the last one are listed as new."""

    first: date
    last: date


@dataclass(frozen=True)
class HomeworkAnswer:
    # The status is about the question's own topic, not about the announcements below.
    # "partial" means that nothing was found, and only some of the subjects could be checked.
    status: Literal["found", "empty", "partial", "unverified", "no_classes"]
    message: str
    assignments: list[HomeworkItem]
    summary_date: date
    unverified_subjects: list[str] = field(default_factory=list)
    # The checked subjects are complete up to this time.
    updated_at: datetime | None = None
    # What else the teachers announced in the period. Every answer lists it, so a family does not
    # miss an exam because it asked the other question.
    exams: list[HomeworkItem] = field(default_factory=list)
    announcements: list[HomeworkItem] = field(default_factory=list)
    # Set when the answer covers a whole week, until the summary date.
    week: Week | None = None
    # The name of the holiday on the summary date.
    holiday: str | None = None


def school_now() -> datetime:
    return datetime.now(AMMAN)


def is_school_day(day: date, holidays: Container[date]) -> bool:
    return day.weekday() in SCHOOL_DAYS and day not in holidays


def school_day_before(day: date, holidays: Container[date]) -> date:
    day -= ONE_DAY
    while not is_school_day(day, holidays):
        day -= ONE_DAY
    return day


def summary_end(day: date, holidays: Container[date]) -> datetime:
    """A day's summary closes at 18:00, or at midnight when there is no school on that day or the next one."""
    if is_school_day(day, holidays) and is_school_day(day + ONE_DAY, holidays):
        return datetime.combine(day, time(18), AMMAN)
    return datetime.combine(day + ONE_DAY, time.min, AMMAN)


def summary_window(now: datetime, holidays: Container[date]) -> tuple[date, datetime, datetime]:
    """Return the summary label and its half-open publication interval in Amman.

    The interval starts where the last school day's summary closed, so the first school day after
    a weekend or a holiday includes what was published on the days off.
    """
    day = now.date()
    if now.time() < time(9):
        day -= ONE_DAY
    return day, summary_end(school_day_before(day, holidays), holidays), summary_end(day, holidays)


def week_summary(day: date, holidays: Container[date]) -> tuple[Week, datetime]:
    """Return the week that is shown on this day, and the start of its publication interval.

    It is the week of the last finished school day, from its Sunday, and this day too when it has
    school. The first school day of a new week therefore still shows the whole week before it. The
    interval ends with the day's own summary, so the week has everything that the day's answer has.
    """
    finished = school_day_before(day, holidays)
    sunday = finished - timedelta(days=(finished.weekday() + 1) % 7)
    last = day if is_school_day(day, holidays) else finished
    return Week(sunday, last), summary_end(school_day_before(sunday, holidays), holidays)


def summary_day(published_at: datetime, until: date, holidays: Container[date]) -> date:
    """The school day whose summary has the post, or its own day when no school day followed until this one."""
    day = published_at.date()
    while day <= until:
        if is_school_day(day, holidays) and published_at < summary_end(day, holidays):
            return day
        day += ONE_DAY
    return published_at.date()


@dataclass(frozen=True)
class HomeworkAnswers:
    parent_grants: Mapping[str, Mapping[str, str]]
    read_assignments: Callable[[str, datetime, datetime], list[HomeworkAssignment]]
    topic: Topic = "homework"

    def answer_for(self, section_id: str, whole_week: bool = False) -> HomeworkAnswer:
        """Answer for the current day only. The synthetic posts do not cover a week."""
        now = school_now()
        day, start, end = summary_window(now, frozenset())
        try:
            assignments = self.read_assignments(section_id, start, end)
            items = []
            for assignment in assignments:
                published = assignment.published_at
                if assignment.section_id != section_id or published is None:
                    continue
                if published.utcoffset() is None:
                    raise HomeworkReadError("Publication time requires a time zone.")
                if start <= published < end and published <= now:
                    items.append(HomeworkItem(
                        assignment.title, assignment.source_link, published.astimezone(AMMAN).date(), day
                    ))
        except HomeworkReadError:
            return HomeworkAnswer("unverified", f"{self.topic.capitalize()} could not be verified.", [], day)
        if items:
            return HomeworkAnswer("found", f"Published {self.topic} for {day}.", items, day)
        return HomeworkAnswer(
            "empty",
            f"No published {self.topic} {'were' if self.topic == 'lessons' else 'was'} found"
            f" for this section for {day}.",
            [], day,
        )
