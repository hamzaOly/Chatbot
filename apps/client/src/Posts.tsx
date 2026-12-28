import { Fragment } from "react";
import type { HomeworkItem, Week } from "./api";
import { formatDate, formatDay, type Language, type TextKey } from "./i18n";

interface Reader { language: Language; t: (key: TextKey, values?: Record<string, string>) => string }

/** Announcements are neither lessons nor homework, so they always have their own headings. */
export const ANNOUNCED = [["exams", "headingExams"], ["announcements", "headingAnnouncements"]] as const;
/** A school-wide announcement is published in every class, and a list of all subjects would hide its text. */
const MAX_NAMED_SUBJECTS = 3;

/** Accept only web addresses and paths on this site. */
export function safeLink(link: string): string | undefined {
  try {
    const url = new URL(link, window.location.origin);
    return url.protocol === "https:" || url.origin === window.location.origin ? url.href : undefined;
  } catch {
    return undefined;
  }
}

/** Every post shows its publication date, unless that is the day of its heading. */
export function Posts({ items, label, day, language, t }: Reader & { items: HomeworkItem[]; label?: string; day?: string }) {
  function subjectsOf({ subjects }: HomeworkItem) {
    if (subjects.length > MAX_NAMED_SUBJECTS) return t("severalSubjects");
    return subjects.map((name, index) => <Fragment key={name}>{index > 0 && t("listSeparator")}<bdi>{name}</bdi></Fragment>);
  }

  return (
    <ul aria-label={label}>
      {items.map((item, index) => {
        const link = item.source_link ? safeLink(item.source_link) : undefined;
        const title = item.title ?? t("untitledPost");
        return (
          <li key={index}>
            {item.subjects.length > 0 && <><strong>{subjectsOf(item)}:</strong>{" "}</>}
            {link
              ? <a href={link} target="_blank" rel="noopener noreferrer" dir="auto">{title}</a>
              : <span dir="auto">{title}</span>}
            {item.published_on !== day && (
              <small>{t("publishedOn", { date: formatDate(language, item.published_on) })}</small>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** The posts of a week under their school days. After the last one they are new, and keep their own day. */
export function PostsByDay({ items, week, dated, language, t }: Reader & {
  items: HomeworkItem[]; week: Week;
  /** Show the date beside the weekday. */
  dated: boolean;
}) {
  return [...new Set(items.map((item) => item.summary_date))].map((day) => {
    const name = formatDay(language, day, dated ? "month" : "weekday");
    const heading = day > week.last ? t("newOnDay", { day: name }) : `${name}:`;
    return (
      <Fragment key={day}>
        <p className="part">{heading}</p>
        <Posts items={items.filter((item) => item.summary_date === day)} label={heading} day={day} language={language} t={t} />
      </Fragment>
    );
  });
}
