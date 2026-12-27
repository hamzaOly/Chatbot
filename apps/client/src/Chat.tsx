import { useEffect, useRef, useState } from "react";
import { api, ApiError, type Child, type Topic, type TopicAnswer } from "./api";
import { Enrollment } from "./Enrollment";
import { formatDate, formatTime, type Language, type TextKey } from "./i18n";
import { firstName, understand, type SmallTalk } from "./understand";

type Result = TopicAnswer | "connectionError" | "childUnavailable";
type Reply = SmallTalk | { enroll: Child } | { child: Child; topic: Topic; result: Result | null };
/** A quick question keeps its meaning, so it follows a language switch. Typed text stays as written. */
type Question = string | { child: Child; topic: Topic } | { enroll: Child };
interface Turn { id: number; question: Question | null; replies: Reply[] }

interface Props {
  children: Child[];
  /** Start with joining the classes, right after the family confirmed its children. */
  enrollFirst: boolean;
  language: Language;
  t: (key: TextKey, values?: Record<string, string>) => string;
  onSessionEnded: () => void;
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

/** First names are enough inside a family, unless two children share one. */
function shortName(child: Child, children: Child[]) {
  const first = firstName(child.name);
  return children.some((other) => other !== child && firstName(other.name) === first) ? child.name : first;
}

/** Accept only web addresses and paths on this site. */
export function safeLink(link: string): string | undefined {
  try {
    const url = new URL(link, window.location.origin);
    return url.protocol === "https:" || url.origin === window.location.origin ? url.href : undefined;
  } catch {
    return undefined;
  }
}

export function Chat({ children, enrollFirst, language, t, onSessionEnded }: Props) {
  const [selected, setSelected] = useState(children[0]?.child_id);
  const [turns, setTurns] = useState<Turn[]>(
    () => (enrollFirst && children[0] ? [{ id: 0, question: null, replies: [{ enroll: children[0] }] }] : []));
  const [topics, setTopics] = useState<Topic[]>([]);
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const busy = turns.some((turn) => turn.replies.some((reply) => typeof reply === "object" && "topic" in reply && !reply.result));
  const child = children.find((item) => item.child_id === selected);

  useEffect(() => {
    if (turns.length) end.current?.scrollIntoView?.({ block: "end" });
  }, [turns]);

  async function read(about: Child, topic: Topic): Promise<Result | "sessionEnded"> {
    try {
      return await api.ask(about.child_id, topic);
    } catch (reason) {
      const status = reason instanceof ApiError ? reason.status : 0;
      if (status === 401) return "sessionEnded";
      return status === 404 ? "childUnavailable" : "connectionError";
    }
  }

  async function ask(question: Question, about: Child[], asked: Topic[]) {
    const id = turns.length;
    const pending = about.flatMap((item) => asked.map((topic) => ({ child: item, topic, result: null })));
    setTurns((current) => [...current, { id, question, replies: pending }]);
    setTopics(asked);
    setSelected(about[about.length - 1].child_id);
    const results = await Promise.all(pending.map((reply) => read(reply.child, reply.topic)));
    if (results.includes("sessionEnded")) return onSessionEnded();
    const replies = pending.map((reply, index) => ({ ...reply, result: results[index] as Result }));
    setTurns((current) => current.map((turn) => (turn.id === id ? { ...turn, replies } : turn)));
  }

  function enroll(question: Question, about: Child) {
    setSelected(about.child_id);
    setTurns((current) => [...current, { id: current.length, question, replies: [{ enroll: about }] }]);
  }

  function send() {
    const text = draft.trim();
    if (!text || !child || busy) return;
    setDraft("");
    const meaning = understand(text, children, child, topics);
    if ("enroll" in meaning) {
      enroll(text, meaning.enroll);
    } else if ("reply" in meaning) {
      if (meaning.child) setSelected(meaning.child.child_id);
      setTurns((current) => [...current, { id: current.length, question: text, replies: [meaning.reply] }]);
    } else {
      void ask(text, meaning.children, meaning.topics);
    }
  }

  function answer(reply: Reply) {
    if (typeof reply === "string") return <p>{t(reply)}</p>;
    if ("enroll" in reply) {
      const about = reply.enroll;
      const following = children[children.findIndex((item) => item.child_id === about.child_id) + 1];
      return (
        <Enrollment
          child={about} name={shortName(about, children)} busy={busy} t={t} onSessionEnded={onSessionEnded}
          next={following ? { child: following, name: shortName(following, children) } : null}
          onLessons={(item) => void ask({ child: item, topic: "lessons" }, [item], ["lessons"])}
          onNext={(item) => enroll({ enroll: item }, item)}
        />
      );
    }
    const { topic, result } = reply;
    const name = shortName(reply.child, children);
    if (result === null) return <p>{t("checking")}</p>;
    if (typeof result === "string") return <p>{t(result, { name })}</p>;
    const date = formatDate(language, result.summary_date);
    // When no subject could be checked, the first line already says so.
    const unchecked = result.status === "unverified" ? [] : result.unverified_subjects;
    return (
      <>
        <p>{t(TOPIC_TEXT[topic][result.status], { name, date })}</p>
        {result.assignments.length > 0 && (
          <ul>
            {result.assignments.map((item, index) => {
              const link = item.source_link ? safeLink(item.source_link) : undefined;
              const title = item.title ?? t("untitledPost");
              return (
                <li key={index}>
                  <strong><bdi>{item.subject}</bdi>:</strong>{" "}
                  {link
                    ? <a href={link} target="_blank" rel="noopener noreferrer" dir="auto">{title}</a>
                    : <span dir="auto">{title}</span>}
                  <small>{t("publishedOn", { date: formatDate(language, item.published_on) })}</small>
                </li>
              );
            })}
          </ul>
        )}
        {unchecked.length > 0 && <p>{t("notChecked", { subjects: unchecked.join(t("listSeparator")) })}</p>}
        {result.updated_at && <p><small>{t("updatedAt", { time: formatTime(language, result.updated_at) })}</small></p>}
      </>
    );
  }

  function questionText(question: Question) {
    if (typeof question === "string") return question;
    if ("enroll" in question) return t("questionClasses", { name: shortName(question.enroll, children) });
    return t(TOPIC_TEXT[question.topic].question, { name: shortName(question.child, children) });
  }

  return (
    <main className="chat">
      <div className="messages" role="log" aria-label={t("chatLabel")}>
        <div className="message assistant"><p>{t(children.length ? "greeting" : "noChildren")}</p></div>
        {turns.map((turn) => (
          <div className="turn" key={turn.id}>
            {turn.question && <div className="message user"><p dir="auto">{questionText(turn.question)}</p></div>}
            {turn.replies.map((reply, index) => (
              <div className="message assistant" key={index}>{answer(reply)}</div>
            ))}
          </div>
        ))}
        <div ref={end} />
      </div>
      {child && (
        <form className="composer" onSubmit={(event) => { event.preventDefault(); send(); }}>
          <fieldset>
            <legend>{t("chooseChild")}</legend>
            {children.map((item) => (
              <label key={item.child_id} className="child">
                <input
                  type="radio" name="child" value={item.child_id}
                  checked={item.child_id === selected} onChange={() => setSelected(item.child_id)}
                />
                <span dir="auto">{shortName(item, children)}</span>
              </label>
            ))}
          </fieldset>
          <div className="quick">
            {(["lessons", "homework"] as const).map((topic) => (
              <button
                key={topic} type="button" aria-disabled={busy}
                onClick={() => { if (!busy) void ask({ child, topic }, [child], [topic]); }}
              >
                {t(TOPIC_TEXT[topic].ask)}
              </button>
            ))}
            <button type="button" aria-disabled={busy} onClick={() => { if (!busy) enroll({ enroll: child }, child); }}>
              {t("askClasses")}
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
  );
}
