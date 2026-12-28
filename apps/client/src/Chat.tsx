import { Fragment, useEffect, useRef, useState } from "react";
import { api, ApiError, type Child, type HomeworkItem, type Topic, type TopicAnswer, type Week } from "./api";
import { Enrollment } from "./Enrollment";
import { ChildPicker, Count, shortName } from "./ChildPicker";
import { formatDate, formatDay, formatTime, type TextKey } from "./i18n";
import { FamilyMessages, type MessagePageProps } from "./Messages";
import { understand, type Asked, type SmallTalk } from "./understand";

type Result = TopicAnswer | "connectionError" | "childUnavailable";
type Reply = SmallTalk | { enroll: Child } | { write: Child } | { child: Child; topic: Topic; result: Result | null };
/** A quick question keeps its meaning, so it follows a language switch. Typed text stays as written. */
type Question = string | { child: Child; topic: Topic; week: boolean } | { enroll: Child };
interface Turn { id: number; question: Question | null; replies: Reply[] }

interface Props extends MessagePageProps {
  children: Child[];
  /** Start with joining the classes, right after the family confirmed its children. */
  enrollFirst: boolean;
  /** New messages from teachers, by child ID. */
  unread: Record<string, number>;
}

const TOPIC_TEXT = {
  homework: {
    ask: "askHomework", question: "questionHomework",
    found: "foundHomework", empty: "emptyHomework", partial: "partialHomework", unverified: "unverifiedHomework",
    no_classes: "noClasses",
  },
  lessons: {
    ask: "askLessons", question: "questionLessons",
    found: "foundLessons", empty: "emptyLessons", partial: "partialLessons", unverified: "unverifiedLessons",
    no_classes: "noClasses",
  },
} as const satisfies Record<Topic, Record<string, TextKey>>;
/** The texts for a whole week. The ones that name no day stay the same. */
const WEEK_TEXT = {
  homework: {
    ...TOPIC_TEXT.homework, question: "questionHomeworkWeek",
    found: "foundHomeworkWeek", empty: "emptyHomeworkWeek", partial: "partialHomeworkWeek",
  },
  lessons: {
    ...TOPIC_TEXT.lessons, question: "questionLessonsWeek",
    found: "foundLessonsWeek", empty: "emptyLessonsWeek", partial: "partialLessonsWeek",
  },
} as const satisfies Record<Topic, Record<string, TextKey>>;
const SEVEN_DAYS = 7 * 24 * 60 * 60 * 1000;
/** Announcements are neither lessons nor homework, so they have their own headings in every answer. */
const ANNOUNCED = [["exams", "headingExams"], ["announcements", "headingAnnouncements"]] as const;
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

export function Chat({ children, enrollFirst, unread, ...page }: Props) {
  const { language, t, onSessionEnded } = page;
  const [selected, setSelected] = useState(children[0]?.child_id);
  const [turns, setTurns] = useState<Turn[]>(
    () => (enrollFirst && children[0] ? [{ id: 0, question: null, replies: [{ enroll: children[0] }] }] : []));
  const [previous, setPrevious] = useState<Asked>({ topics: [], week: false });
  const [draft, setDraft] = useState("");
  const [writing, setWriting] = useState(false); // The child's teachers are shown in place of the chat.
  const latest = useRef<HTMLDivElement>(null);
  const busy = turns.some((turn) => turn.replies.some((reply) => typeof reply === "object" && "topic" in reply && !reply.result));
  const child = children.find((item) => item.child_id === selected);

  useEffect(() => {
    // An answer can be taller than a phone's screen, so it is shown from its question on.
    latest.current?.scrollIntoView?.({ block: "start" });
  }, [turns]);

  async function read(about: Child, topic: Topic, week: boolean): Promise<Result | "sessionEnded"> {
    try {
      return await api.ask(about.child_id, topic, week);
    } catch (reason) {
      const status = reason instanceof ApiError ? reason.status : 0;
      if (status === 401) return "sessionEnded";
      return status === 404 ? "childUnavailable" : "connectionError";
    }
  }

  async function ask(question: Question, about: Child[], asked: Asked) {
    const id = turns.length;
    const pending = about.flatMap((item) => asked.topics.map((topic) => ({ child: item, topic, result: null })));
    setTurns((current) => [...current, { id, question, replies: pending }]);
    setPrevious(asked);
    setSelected(about[about.length - 1].child_id);
    const results = await Promise.all(pending.map((reply) => read(reply.child, reply.topic, asked.week)));
    if (results.includes("sessionEnded")) return onSessionEnded();
    const replies = pending.map((reply, index) => ({ ...reply, result: results[index] as Result }));
    setTurns((current) => current.map((turn) => (turn.id === id ? { ...turn, replies } : turn)));
  }

  /** The question of a button. */
  function press(about: Child, topic: Topic, week = false) {
    if (!busy) void ask({ child: about, topic, week }, [about], { topics: [topic], week });
  }

  function enroll(question: Question, about: Child) {
    setSelected(about.child_id);
    setTurns((current) => [...current, { id: current.length, question, replies: [{ enroll: about }] }]);
  }

  function send() {
    const text = draft.trim();
    if (!text || !child || busy) return;
    setDraft("");
    const meaning = understand(text, children, child, previous);
    if ("enroll" in meaning) {
      enroll(text, meaning.enroll);
    } else if ("write" in meaning) {
      setSelected(meaning.write.child_id);
      setTurns((current) => [...current, { id: current.length, question: text, replies: [meaning] }]);
    } else if ("reply" in meaning) {
      if (meaning.child) setSelected(meaning.child.child_id);
      setTurns((current) => [...current, { id: current.length, question: text, replies: [meaning.reply] }]);
    } else {
      void ask(text, meaning.children, { topics: meaning.topics, week: meaning.week });
    }
  }

  function subjectsOf({ subjects }: HomeworkItem) {
    if (subjects.length > MAX_NAMED_SUBJECTS) return t("severalSubjects");
    return subjects.map((name, index) => <Fragment key={name}>{index > 0 && t("listSeparator")}<bdi>{name}</bdi></Fragment>);
  }

  /** Every post shows its publication date, unless that is the day of its heading. */
  function posts(items: HomeworkItem[], label?: string, day?: string) {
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
  function postsByDay({ assignments, summary_date: current }: TopicAnswer, week: Week) {
    // A longer period has the same weekday twice, so the headings also need the date.
    const last = Date.parse(current) - Date.parse(week.first) < SEVEN_DAYS ? "weekday" : "month";
    return [...new Set(assignments.map((item) => item.summary_date))].map((day) => {
      const name = formatDay(language, day, last);
      const heading = day > week.last ? t("newOnDay", { day: name }) : `${name}:`;
      return (
        <Fragment key={day}>
          <p className="part">{heading}</p>
          {posts(assignments.filter((item) => item.summary_date === day), heading, day)}
        </Fragment>
      );
    });
  }

  function period(first: string, last: string) {
    if (first === last) return formatDay(language, last);
    const sameMonth = first.slice(0, 7) === last.slice(0, 7);
    return t("daysFromTo", {
      first: formatDay(language, first, sameMonth ? "day" : "month"), last: formatDay(language, last),
    });
  }

  function answer(reply: Reply, later: Reply[]) {
    if (typeof reply === "string") return <p>{t(reply)}</p>;
    if ("enroll" in reply) {
      const about = reply.enroll;
      const following = children[children.findIndex((item) => item.child_id === about.child_id) + 1];
      return (
        <Enrollment
          child={about} name={shortName(about, children)} busy={busy} t={t} onSessionEnded={onSessionEnded}
          next={following ? { child: following, name: shortName(following, children) } : null}
          onLessons={(item) => press(item, "lessons")}
          onNext={(item) => enroll({ enroll: item }, item)}
        />
      );
    }
    if ("write" in reply) {
      return (
        <>
          <p>{t("offerTeacher", { name: shortName(reply.write, children) })}</p>
          <div className="choices">
            <button onClick={() => { setSelected(reply.write.child_id); setWriting(true); }}>{t("askTeacher")}</button>
          </div>
        </>
      );
    }
    const { topic, result } = reply;
    const name = shortName(reply.child, children);
    if (result === null) return <p>{t("checking")}</p>;
    if (typeof result === "string") return <p>{t(result, { name })}</p>;
    const { status, summary_date: current, week, holiday } = result;
    const opening = week
      // Without posts, the answer is also about the days off after the week.
      ? t(WEEK_TEXT[topic][status], { name, period: period(week.first, status === "found" ? week.last : current) })
      : t(TOPIC_TEXT[topic][status], { name, date: formatDate(language, current) });
    // When no subject could be checked, the first line already says so.
    const unchecked = status === "unverified" ? [] : result.unverified_subjects;
    // One question about both topics gets two answers with the same announcements. The last one shows them.
    const repeated = later.some((other) => typeof other === "object" && "topic" in other
      && other.child === reply.child && other.result !== null && typeof other.result === "object");
    return (
      <>
        {holiday && <p className="holiday">{t("noSchoolOn", { day: formatDay(language, current), holiday })}</p>}
        <p>{opening}</p>
        {week ? postsByDay(result, week) : result.assignments.length > 0 && posts(result.assignments)}
        {!repeated && ANNOUNCED.map(([part, heading]) => result[part].length > 0 && (
          <Fragment key={part}>
            <p className="part">{t(heading)}</p>
            {posts(result[part], t(heading))}
          </Fragment>
        ))}
        {unchecked.length > 0 && <p>{t("notChecked", { subjects: unchecked.join(t("listSeparator")) })}</p>}
        {result.updated_at && <p><small>{t("updatedAt", { time: formatTime(language, result.updated_at) })}</small></p>}
        {!week && status !== "no_classes" && (
          <div className="choices">
            <button aria-disabled={busy} onClick={() => press(reply.child, topic, true)}>{t("askWeek")}</button>
          </div>
        )}
      </>
    );
  }

  function questionText(question: Question) {
    if (typeof question === "string") return question;
    if ("enroll" in question) return t("questionClasses", { name: shortName(question.enroll, children) });
    const texts = question.week ? WEEK_TEXT : TOPIC_TEXT;
    return t(texts[question.topic].question, { name: shortName(question.child, children) });
  }

  // The chat stays in the page while a conversation covers it, so nothing in it is lost.
  return (
    <>
      {writing && child && (
        <FamilyMessages
          {...page} children={children} child={child} unread={unread} onSelect={setSelected}
          onClose={() => setWriting(false)}
        />
      )}
      <main className="chat" hidden={writing}>
        <div className="messages" role="log" aria-label={t("chatLabel")}>
          <div className="message assistant"><p>{t(children.length ? "greeting" : "noChildren")}</p></div>
          {turns.map((turn) => (
            <div className="turn" key={turn.id} ref={turn.id === turns.length - 1 ? latest : null}>
              {turn.question && <div className="message user"><p dir="auto">{questionText(turn.question)}</p></div>}
              {turn.replies.map((reply, index) => (
                <div className="message assistant" key={index}>{answer(reply, turn.replies.slice(index + 1))}</div>
              ))}
            </div>
          ))}
        </div>
        {child && (
          <form className="composer" onSubmit={(event) => { event.preventDefault(); send(); }}>
            <ChildPicker children={children} selected={child} unread={unread} onSelect={setSelected} t={t} />
            <div className="quick">
              {(["lessons", "homework"] as const).map((topic) => (
                <button
                  key={topic} type="button" aria-disabled={busy} onClick={() => press(child, topic)}
                >
                  {t(TOPIC_TEXT[topic].ask)}
                </button>
              ))}
              <button type="button" aria-disabled={busy} onClick={() => { if (!busy) enroll({ enroll: child }, child); }}>
                {t("askClasses")}
              </button>
              <button type="button" onClick={() => setWriting(true)}>
                {t("askTeacher")}<Count value={unread[child.child_id]} t={t} />
              </button>
            </div>
            <div className="write">
              <input
                type="text" value={draft} maxLength={300} autoComplete="off" dir={draft ? "auto" : undefined}
                aria-label={t("inputLabel")} placeholder={t("inputHint")}
                onChange={(event) => setDraft(event.target.value)}
              />
              <button className="primary" type="submit" aria-disabled={busy || !draft.trim()}>{t("send")}</button>
            </div>
          </form>
        )}
      </main>
    </>
  );
}
