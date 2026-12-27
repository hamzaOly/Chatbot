import { useState, type FormEvent } from "react";
import type { Run, Translate } from "./Admin";
import { adminApi, type ClassInfo, type FoundConversations } from "./adminApi";
import type { Conversation } from "./api";
import { formatTime, type Language } from "./i18n";
import { MessageList } from "./Messages";

/** Whose messages families cannot send yet: classes without a teacher, and teachers who never opened the app. */
export function TeacherStatus({ classes, t }: { classes: ClassInfo[]; t: Translate }) {
  const without = classes.filter((item) => !item.teacher_email);
  if (without.length === classes.length) return <p>{t("adminNoTeachers")}</p>;
  const inactive = new Map<string, ClassInfo[]>();
  for (const item of classes.filter(({ teacher_email, teacher_active }) => teacher_email && !teacher_active)) {
    inactive.set(item.teacher_email, [...(inactive.get(item.teacher_email) ?? []), item]);
  }
  const names = (items: ClassInfo[]) =>
    items.map((item) => `${item.subject} ${item.grade} ${item.section}`).join(t("listSeparator"));
  return (
    <>
      {without.length > 0 && (
        <details>
          <summary className="warning">{t("adminWithoutTeacher", { count: String(without.length) })}</summary>
          <p>{names(without)}</p>
        </details>
      )}
      {inactive.size > 0 && (
        <details>
          <summary>{t("adminInactiveTeachers", { count: String(inactive.size) })}</summary>
          <ul className="rows">
            {[...inactive].map(([email, items]) => (
              <li key={email}>
                <span>{items[0]!.teacher && <><bdi>{items[0]!.teacher}</bdi> · </>}<bdi dir="ltr">{email}</bdi></span>
                <small>{names(items)}</small>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

/** Conversations without their text. Opening one is recorded, and nobody's new messages change. */
export function MessagePanel({ latest, language, t, run }: {
  /** The conversations that wait longest for an answer. */
  latest: FoundConversations; language: Language; t: Translate; run: Run;
}) {
  const [name, setName] = useState("");
  const [found, setFound] = useState<FoundConversations | null>(null);
  const [opened, setOpened] = useState<{ id: number; talk: Conversation } | null>(null);
  const shown = found ?? latest;

  async function find(event: FormEvent) {
    event.preventDefault();
    setOpened(null);
    setFound(null);
    const result = await run(() => adminApi.findConversations(name), null);
    if (result) setFound(result);
  }

  async function open(id: number) {
    if (!window.confirm(t("adminConfirmOpen"))) return;
    setOpened(null);
    const talk = await run(() => adminApi.openConversation(id), null);
    if (talk) setOpened({ id, talk });
  }

  return (
    <section>
      <h2>{t("adminMessages")}</h2>
      <p>{t("adminMessageTotal", { total: String(latest.total), waiting: String(latest.waiting) })}</p>
      {latest.total > 0 && (
        <details>
          <summary>{t("adminShowMessages")}</summary>
          <form className="fields" onSubmit={(event) => void find(event)}>
            <label>{t("adminMessageFind")}
              <input maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />
            </label>
            <button>{t("adminFind")}</button>
            <small>{t("adminMessageHint")}</small>
          </form>
          {shown.conversations.length === 0 && <p>{t("adminNotFound")}</p>}
          <ul className="rows talks">
            {shown.conversations.map((item) => (
              <li key={item.conversation_id}>
                <span>
                  {t("adminConversation", {
                    name: item.student, grade: item.grade, section: item.section, subject: item.subject,
                    teacher: item.teacher || "-", count: String(item.messages),
                  })}
                </span>
                <button onClick={() => void open(item.conversation_id)}>{t("adminOpenConversation")}</button>
                <small>
                  {item.waiting_since
                    ? t("adminWaiting", { time: formatTime(language, item.waiting_since) })
                    : t("adminAnswered", { time: formatTime(language, item.last_at) })}
                </small>
                {opened?.id === item.conversation_id && (
                  <div className="result review">
                    <MessageList talk={opened.talk} own="family" language={language} t={t} />
                    <button onClick={() => setOpened(null)}>{t("adminClose")}</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
          {shown.more && <p>{t("adminMoreMessages")}</p>}
        </details>
      )}
    </section>
  );
}
