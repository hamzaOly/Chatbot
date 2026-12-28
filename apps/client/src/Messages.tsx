import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  api, ApiError, conversationPath, type Child, type Conversation, type InboxItem, type SubjectTeacher,
} from "./api";
import { ChildPicker, Count, shortName } from "./ChildPicker";
import { codeKey, formatTime, type Language, type TextKey } from "./i18n";
import { useBackButton, useRefresh } from "./refresh";

type Translate = (key: TextKey, values?: Record<string, string>) => string;

/** The callbacks must keep their identity between renders, because loading depends on them. */
export interface MessagePageProps {
  language: Language;
  t: Translate;
  /** Messages were read or sent, so the counts beside the buttons may have changed. */
  onSeen: () => void;
  onSessionEnded: () => void;
}

const LIST_SECONDS = 30;
const CONVERSATION_SECONDS = 15;
/** The server accepts this many characters. */
const MAX_LENGTH = 2000;

/** Unsent text by conversation. It survives moving between pages, until the session ends. */
const drafts = new Map<string, string>();
export const forgetDrafts = () => drafts.clear();
export const hasUnsentText = () => [...drafts.values()].some((text) => text.trim() !== "");

const newestId = (talk: Conversation | null) => talk?.messages.at(-1)?.message_id ?? 0;

/** A view's title and Back button. The title takes the focus, so a screen reader says what opened. */
function ViewHeading({ title, detail, onBack, t }: {
  title: string; detail?: string; onBack?: () => void; t: Translate;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const opened = onBack !== undefined;
  useEffect(() => { if (opened) heading.current?.focus(); }, [opened]);
  return (
    <div className="view-heading">
      {onBack && <button onClick={onBack}>{t("back")}</button>}
      <div>
        <h1 ref={heading} tabIndex={-1} dir="auto">{title}</h1>
        {detail && <small dir="auto">{detail}</small>}
      </div>
    </div>
  );
}

/** Messages with their sender and time. The own side is the reader's, or the family's for an administrator. */
export function MessageList({ talk, own, language, t }: {
  talk: Conversation; own: "family" | "teacher"; language: Language; t: Translate;
}) {
  return (
    <>
      {talk.older_hidden && <p className="message assistant">{t("olderHidden")}</p>}
      {talk.messages.length === 0 && <p className="message assistant">{t("conversationNone")}</p>}
      {talk.messages.map((item) => {
        const side = t(item.from_teacher ? "sideTeacher" : "sideFamily");
        const sender = item.sender ? `${side}: ${item.sender}` : side;
        return (
          <div key={item.message_id} className={item.from_teacher === (own === "teacher") ? "message user" : "message assistant"}>
            <p className="written" dir="auto">{item.text}</p>
            <small><bdi>{item.mine ? t("you") : sender}</bdi> · {formatTime(language, item.sent_at)}</small>
          </div>
        );
      })}
    </>
  );
}

interface ConversationProps extends MessagePageProps {
  path: string;
  own: "family" | "teacher";
  title: string;
  detail: string;
  onBack: () => void;
  onSignInAgain?: () => void;
}

/** One conversation, for the family or for the teacher. New messages appear while it is open. */
function ConversationView({
  path, own, title, detail, language, t, onBack, onSeen, onSessionEnded, onSignInAgain,
}: ConversationProps) {
  const [talk, setTalk] = useState<Conversation | null>(null);
  const [failed, setFailed] = useState<TextKey | null>(null);
  const [draft, setDraft] = useState(() => drafts.get(path) ?? "");
  const [unsent, setUnsent] = useState<TextKey | null>(null);
  const [sending, setSending] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const goBack = useBackButton(onBack);
  const newest = newestId(talk);

  const show = useCallback((next: Conversation) => {
    // An answer that started before the last message was sent arrives without it.
    setTalk((current) => (newestId(next) < newestId(current) ? current : next));
    setFailed(null);
  }, []);

  /** Leave the page when access ended. Otherwise return the reason to show. */
  const explain = useCallback((reason: unknown, otherwise: TextKey): TextKey | null => {
    const error = reason instanceof ApiError ? reason : undefined;
    if (error?.status === 401) onSessionEnded();
    else if (error?.code === "sign_in_again") onSignInAgain?.();
    else if (error?.status === 404) { setTalk(null); setFailed("conversationGone"); }
    else return codeKey("error", error?.code, otherwise);
    return null;
  }, [onSessionEnded, onSignInAgain]);

  const load = useCallback(async () => {
    try {
      show(await api.conversation(path));
    } catch (reason) {
      const key = explain(reason, "connectionError");
      if (key) setFailed(key);
    }
  }, [path, show, explain]);
  useRefresh(load, CONVERSATION_SECONDS);

  useEffect(() => {
    if (!newest) return;
    end.current?.scrollIntoView?.({ block: "end" });
    onSeen();
  }, [newest, onSeen]);

  function write(text: string) {
    setDraft(text);
    drafts.set(path, text);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    setUnsent(null);
    try {
      show(await api.sendMessage(path, text));
      write("");
    } catch (reason) {
      const key = explain(reason, "messageUnsent");
      // The message may have arrived although the answer was lost. Look before asking to send it again.
      const now = key === "messageUnsent" ? await api.conversation(path).catch(() => null) : null;
      if (now) show(now);
      if (now?.messages.some((item) => item.mine && item.message_id > newest && item.text === text)) write("");
      else setUnsent(key);
    } finally {
      setSending(false);
    }
  }

  return (
    <main className="chat">
      <ViewHeading title={title} detail={detail} onBack={goBack} t={t} />
      <div className="messages" role="log" aria-label={t("conversationLabel")}>
        <p className="message assistant">{t(own === "teacher" ? "noticeTeacher" : "noticeFamily")}</p>
        {talk && <MessageList talk={talk} own={own} language={language} t={t} />}
        {!talk && !failed && <p className="message assistant">{t("loading")}</p>}
        <div ref={end} />
      </div>
      {failed && <p className="notice" role="alert">{t(failed)}</p>}
      {unsent && <p className="notice" role="alert">{t(unsent)}</p>}
      {talk && !talk.can_write && <p className="notice">{t("error_teacher_inactive")}</p>}
      {talk?.can_write && (
        <form className="composer" onSubmit={(event) => void send(event)}>
          <div className="write">
            <textarea
              rows={2} maxLength={MAX_LENGTH} value={draft} dir={draft ? "auto" : undefined}
              aria-label={t("messageLabel")} placeholder={t("messageHint")}
              onChange={(event) => { write(event.target.value); setUnsent(null); }}
            />
            <button className="primary" type="submit" aria-disabled={sending || !draft.trim()}>{t("send")}</button>
          </div>
        </form>
      )}
    </main>
  );
}

/** A list whose entries open a conversation. Without entries, a text says why. */
function ConversationList<Item>({ items, failed, empty, children, t }: {
  items: Item[] | null; failed: string | null; empty: string; children: (item: Item) => ReactNode; t: Translate;
}) {
  return (
    <div className="conversations">
      {failed && <p className="notice" role="alert">{failed}</p>}
      {!items && !failed && <p role="status">{t("loading")}</p>}
      {items?.length === 0 && <p>{empty}</p>}
      <ul>{items?.map(children)}</ul>
    </div>
  );
}

/** Choose a child and a subject, then write to its teacher. */
export function FamilyMessages({ children, child, unread, onSelect, onClose, ...page }: MessagePageProps & {
  children: Child[]; child: Child; unread: Record<string, number>; onSelect: (id: string) => void; onClose: () => void;
}) {
  const { t, onSessionEnded } = page;
  const id = child.child_id;
  const name = shortName(child, children);
  // Kept by child, so a late answer about one child never appears under another.
  const [teachers, setTeachers] = useState<Record<string, SubjectTeacher[] | null>>({});
  const [failed, setFailed] = useState<TextKey | null>(null);
  const [open, setOpen] = useState<SubjectTeacher | null>(null);
  const goBack = useBackButton(onClose);

  const load = useCallback(async () => {
    if (open) return; // It loads again when the conversation closes.
    const keep = (found: SubjectTeacher[] | null) => setTeachers((all) => ({ ...all, [id]: found }));
    try {
      keep(await api.teachers(id));
      setFailed(null);
    } catch (reason) {
      const status = reason instanceof ApiError ? reason.status : 0;
      if (status === 401) return onSessionEnded();
      if (status === 404) keep(null);
      setFailed(status === 404 ? "childUnavailable" : "connectionError");
    }
  }, [id, open, onSessionEnded]);
  useRefresh(load, LIST_SECONDS);

  if (open) {
    return (
      <ConversationView
        {...page} path={conversationPath.family(id, open.class_id)} own="family"
        title={[open.subject, open.teacher].filter(Boolean).join(" · ")} detail={t("aboutChild", { name })}
        onBack={() => setOpen(null)}
      />
    );
  }
  return (
    <main className="chat">
      <ViewHeading title={t("teachersOf", { name })} onBack={goBack} t={t} />
      {children.length > 1 && (
        <div className="choose-child">
          <ChildPicker
            children={children} selected={child} unread={unread} t={t}
            onSelect={(next) => { setFailed(null); onSelect(next); }}
          />
        </div>
      )}
      <ConversationList
        items={teachers[id] ?? null} failed={failed && t(failed, { name })} empty={t("teachersNone", { name })} t={t}
      >
        {(item) => (
          <li key={item.class_id}>
            <button disabled={!item.active && !item.started} onClick={() => setOpen(item)}>
              <strong><bdi>{item.subject}</bdi><Count value={item.unread} t={t} /></strong>
              {item.teacher && <span dir="auto">{item.teacher}</span>}
              {!item.active && <small>{t("teacherInactive")}</small>}
            </button>
          </li>
        )}
      </ConversationList>
    </main>
  );
}

/** A teacher's conversations with families, those with new messages first. */
export function TeacherMessages({ onSignInAgain, ...page }: MessagePageProps & { onSignInAgain: () => void }) {
  const { language, t, onSessionEnded } = page;
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [failed, setFailed] = useState<TextKey | null>(null);
  const [open, setOpen] = useState<InboxItem | null>(null);
  const [expired, setExpired] = useState(false);
  const expire = useCallback(() => setExpired(true), []);

  const load = useCallback(async () => {
    if (open) return;
    try {
      setItems(await api.inbox());
      setFailed(null);
    } catch (reason) {
      const error = reason instanceof ApiError ? reason : undefined;
      if (error?.status === 401) onSessionEnded();
      else if (error?.code === "sign_in_again") expire();
      else setFailed("connectionError");
    }
  }, [open, onSessionEnded, expire]);
  useRefresh(load, LIST_SECONDS);

  const classOf = ({ grade, section, subject }: InboxItem) => t("inboxClass", { grade, section, subject });
  if (expired) {
    return (
      <main className="welcome">
        <p>{t("signInAgain")}</p>
        <button className="primary" onClick={onSignInAgain}>{t("signInAgainButton")}</button>
      </main>
    );
  }
  if (open) {
    return (
      <ConversationView
        {...page} path={conversationPath.teacher(open.conversation_id)} own="teacher"
        title={open.student} detail={classOf(open)} onBack={() => setOpen(null)} onSignInAgain={expire}
      />
    );
  }
  return (
    <main className="chat">
      <ViewHeading title={t("openMessages")} t={t} />
      <ConversationList items={items} failed={failed && t(failed)} empty={t("inboxNone")} t={t}>
        {(item) => (
          <li key={item.conversation_id}>
            <button onClick={() => setOpen(item)}>
              <strong><bdi>{item.student}</bdi><Count value={item.unread} t={t} /></strong>
              <span>{classOf(item)}</span>
              <span className="preview" dir="auto">
                {item.last_from_teacher ? t("inboxAnswer", { text: item.last_text }) : item.last_text}
              </span>
              <small>{formatTime(language, item.last_at)}</small>
            </button>
          </li>
        )}
      </ConversationList>
    </main>
  );
}
