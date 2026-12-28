"""The administrator's archive: the stored posts of a section and week in the running term.

Nothing is stored for it. Each week is worked out from the posts and holidays, so it is deleted with them.
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .families import Families
from .homework import AMMAN, HomeworkItem, Week, school_weeks, summary_end, summary_start, summary_window
from .models import ClassInvite, Section, Term
from .posts import (
    ANNOUNCED, last_due_read, list_posts, newest_first, published_posts, section_classes, term_holidays,
)
from .student_list import section_order


@dataclass(frozen=True)
class ArchiveSection:
    section_id: int
    grade: str
    section: str


@dataclass(frozen=True)
class ArchiveChoices:
    # Only sections with classes, because the others have no posts.
    sections: list[ArchiveSection]
    # The newest week first. A term has none before its first school day.
    weeks: list[Week]


@dataclass(frozen=True)
class ArchivedWeek:
    week: Week
    lessons: list[HomeworkItem]
    homework: list[HomeworkItem]
    exams: list[HomeworkItem]
    announcements: list[HomeworkItem]
    # Subjects that were not read after the week, so some of their posts may be missing.
    unverified_subjects: list[str]


@dataclass(frozen=True)
class Archive:
    families: Families

    def _weeks(self, session: Session, now: datetime, holidays: dict[date, str]) -> tuple[date, list[Week]]:
        day, _, _ = summary_window(now, holidays)
        first_day = session.scalar(select(Term.starts_on).where(*self.families.running_term()))
        return day, [] if first_day is None else school_weeks(first_day, day, holidays)

    def choices(self) -> ArchiveChoices:
        now = self.families.clock().astimezone(AMMAN)
        with self.families.sessions() as session:
            _, weeks = self._weeks(session, now, term_holidays(session))
            sections = session.scalars(select(Section).where(Section.id.in_(
                select(ClassInvite.section_id).join(Term, Term.id == ClassInvite.term_id)
                .where(*self.families.running_term())
            ))).all()
        return ArchiveChoices([
            ArchiveSection(item.id, item.grade, item.name)
            for item in sorted(sections, key=lambda item: section_order((item.grade, item.name_key)))
        ], weeks)

    def week(self, section_id: int, first: date) -> ArchivedWeek | None:
        """The posts of the summaries of one week, or None when the section or the week is not a choice.

        The latest week also has the posts of the days off after it, as families see them, until the
        next school day takes them into its own week.
        """
        now = self.families.clock().astimezone(AMMAN)
        with self.families.sessions() as session:
            holidays = term_holidays(session)
            day, weeks = self._weeks(session, now, holidays)
            week = next((item for item in weeks if item.first == first), None)
            classes = section_classes(session, section_id)
            if week is None or not classes:
                return None
            until = day if week == weeks[0] else week.last
            end = summary_end(until, holidays)
            posts = published_posts(
                session, classes, ("lessons", "homework", *ANNOUNCED), summary_start(week.first, holidays), end, now)
        listed = list_posts(classes, posts, until, holidays)
        newest_first(listed)
        needed = min(end, last_due_read(now))
        return ArchivedWeek(
            week, listed["lessons"], listed["homework"], listed["exams"], listed["announcements"],
            [item.subject for item in classes if item.read_at is None or item.read_at < needed],
        )
