import { useCallback, useEffect, useState } from "react";
import { api, ApiError, NO_MESSAGES, type Child, type MessageStatus, type User } from "./api";
import { Admin } from "./Admin";
import { Archive } from "./Archive";
import { Chat } from "./Chat";
import { Count } from "./ChildPicker";
import { Invitation } from "./Invitation";
import { forgetInvite, readInvite } from "./invite";
import { savedLanguage, saveLanguage, translate, type TextKey } from "./i18n";
import { forgetDrafts, TeacherMessages } from "./Messages";
import { useRefresh } from "./refresh";
import { SignIn } from "./SignIn";
import { UpdateBar } from "./Update";

type View =
  | { name: "loading" }
  | { name: "error" }
  | { name: "signed-out"; notice: TextKey | null }
  | { name: "signed-in"; user: User; children: Child[] };

type Page = "admin" | "archive" | "chat" | "teacher";
const PAGE_TEXT = {
  admin: "openAdmin", archive: "openArchive", chat: "openChat", teacher: "openMessages",
} as const satisfies Record<Page, TextKey>;

const STATUS_SECONDS = 30;

/** The pages this account can open. The first one opens by default. */
function pagesFor(view: View, { teaches }: MessageStatus): Page[] {
  if (view.name !== "signed-in") return [];
  const admin = view.user.role === "admin";
  return [
    ...(admin ? ["admin" as const, "archive" as const] : []),
    // A teacher without children has nothing to ask the chat about.
    ...(admin || view.children.length || !teaches ? ["chat" as const] : []),
    ...(teaches ? ["teacher" as const] : []),
  ];
}

export function App() {
  const [language, setLanguage] = useState(savedLanguage);
  const [view, setView] = useState<View>({ name: "loading" });
  const [invite, setInvite] = useState(readInvite);
  const [status, setStatus] = useState(NO_MESSAGES);
  const [chosen, setChosen] = useState<Page | null>(null);
  const [enrollFirst, setEnrollFirst] = useState(false);
  const [signOutFailed, setSignOutFailed] = useState(false);
  const t = (key: TextKey, values?: Record<string, string>) => translate(language, key, values);
  const pages = invite === null ? pagesFor(view, status) : [];
  const page = chosen && pages.includes(chosen) ? chosen : pages[0];
  const unread: Record<Page, number> = {
    admin: 0, archive: 0, teacher: status.unread_as_teacher,
    chat: Object.values(status.unread_by_child).reduce((sum, count) => sum + count, 0),
  };
  const signedIn = view.name === "signed-in";
  const other = language === "ar" ? "en" : "ar";

  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.title = translate(language, "appName");
  }, [language]);

  const endSession = useCallback((notice: TextKey | null = "sessionEnded") => {
    forgetDrafts();
    setEnrollFirst(false);
    setStatus(NO_MESSAGES);
    setView({ name: "signed-out", notice });
  }, []);

  const load = useCallback(async () => {
    setView({ name: "loading" });
    setSignOutFailed(false);
    try {
      const [user, children, messages] = await Promise.all([
        api.me(), api.children(), api.messageStatus().catch(() => NO_MESSAGES),
      ]);
      setStatus(messages);
      setView({ name: "signed-in", user, children });
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) endSession(null);
      else setView({ name: "error" });
    }
  }, [endSession]);

  useEffect(() => { void load(); }, [load]);

  const refreshStatus = useCallback(async () => {
    if (!signedIn) return;
    try {
      setStatus(await api.messageStatus());
    } catch (reason) {
      // Another failure keeps the last counts, and the next try comes soon.
      if (reason instanceof ApiError && reason.status === 401) endSession();
    }
  }, [signedIn, endSession]);
  useRefresh(refreshStatus, STATUS_SECONDS, STATUS_SECONDS);

  // Opening a link in a tab that already shows this page changes only the part after #.
  useEffect(() => {
    const update = () => setInvite((current) => readInvite() ?? current);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  function finishInvitation() {
    forgetInvite();
    setInvite(null);
    setEnrollFirst(true);
    setChosen("chat");
    void load();
  }

  function open(next: Page) {
    setChosen(next);
    setEnrollFirst(false);
    if (page === "admin") void load(); // The administrator may have changed their own children.
  }

  async function signOut() {
    setSignOutFailed(false);
    try {
      await api.signOut();
    } catch (reason) {
      // A 401 means the session is already over. Anything else may have left it active.
      if (!(reason instanceof ApiError && reason.status === 401)) return setSignOutFailed(true);
    }
    endSession(null);
  }

  return (
    <div className="app">
      <header>
        <strong className="brand">{t("appName")}</strong>
        <div className="actions">
          {view.name === "signed-in" && view.user.name && <span className="user" dir="auto">{view.user.name}</span>}
          <button lang={other} onClick={() => { saveLanguage(other); setLanguage(other); }}>
            {translate(other, "languageName")}
          </button>
          {signedIn && <button onClick={() => void signOut()}>{t("signOut")}</button>}
        </div>
      </header>
      <UpdateBar t={t} />
      {pages.length > 1 && (
        <nav className="pages" aria-label={t("pagesLabel")}>
          {pages.map((name) => (
            <button key={name} aria-current={name === page ? "page" : undefined} onClick={() => { if (name !== page) open(name); }}>
              {t(PAGE_TEXT[name])}<Count value={unread[name]} t={t} />
            </button>
          ))}
        </nav>
      )}
      {signOutFailed && <p className="notice" role="alert">{t("signOutFailed")}</p>}
      {view.name === "loading" && <main className="welcome"><p role="status">{t("loading")}</p></main>}
      {view.name === "error" && (
        <main className="welcome" role="alert">
          <p>{t("connectionError")}</p>
          <button className="primary" onClick={() => void load()}>{t("retry")}</button>
        </main>
      )}
      {view.name === "signed-out" && (
        <SignIn language={language} notice={view.notice} invited={invite !== null} t={t} onSignedIn={() => void load()} />
      )}
      {view.name === "signed-in" && invite !== null && (
        <Invitation key={invite} invite={invite} t={t} onFinished={finishInvitation} onSessionEnded={endSession} />
      )}
      {page === "admin" && <Admin language={language} t={t} onSessionEnded={endSession} />}
      {page === "archive" && <Archive language={language} t={t} onSessionEnded={endSession} />}
      {view.name === "signed-in" && page === "chat" && (
        <Chat
          children={view.children} enrollFirst={enrollFirst} unread={status.unread_by_child} language={language} t={t}
          onSeen={refreshStatus} onSessionEnded={endSession}
        />
      )}
      {page === "teacher" && (
        <TeacherMessages
          language={language} t={t} onSeen={refreshStatus} onSessionEnded={endSession} onSignInAgain={() => void signOut()}
        />
      )}
    </div>
  );
}
