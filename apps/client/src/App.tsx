import { useCallback, useEffect, useState } from "react";
import { api, ApiError, type Child, type User } from "./api";
import { Admin } from "./Admin";
import { Chat } from "./Chat";
import { Invitation } from "./Invitation";
import { forgetInvite, readInvite } from "./invite";
import { savedLanguage, saveLanguage, translate, type TextKey } from "./i18n";
import { SignIn } from "./SignIn";

type View =
  | { name: "loading" }
  | { name: "error" }
  | { name: "signed-out"; notice: TextKey | null }
  | { name: "signed-in"; user: User; children: Child[] };

export function App() {
  const [language, setLanguage] = useState(savedLanguage);
  const [view, setView] = useState<View>({ name: "loading" });
  const [invite, setInvite] = useState(readInvite);
  const [managing, setManaging] = useState(true);
  const [enrollFirst, setEnrollFirst] = useState(false);
  const [signOutFailed, setSignOutFailed] = useState(false);
  const t = (key: TextKey, values?: Record<string, string>) => translate(language, key, values);
  const showAdmin = view.name === "signed-in" && view.user.role === "admin" && invite === null;
  const other = language === "ar" ? "en" : "ar";

  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.title = translate(language, "appName");
  }, [language]);

  const load = useCallback(async () => {
    setView({ name: "loading" });
    setSignOutFailed(false);
    try {
      const [user, children] = await Promise.all([api.me(), api.children()]);
      setView({ name: "signed-in", user, children });
    } catch (reason) {
      const signedOut = reason instanceof ApiError && reason.status === 401;
      setView(signedOut ? { name: "signed-out", notice: null } : { name: "error" });
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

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
    setManaging(false);
    void load();
  }

  function endSession() {
    setEnrollFirst(false);
    setView({ name: "signed-out", notice: "sessionEnded" });
  }

  async function signOut() {
    setSignOutFailed(false);
    setEnrollFirst(false);
    try {
      await api.signOut();
    } catch (reason) {
      // A 401 means the session is already over. Anything else may have left it active.
      if (!(reason instanceof ApiError && reason.status === 401)) return setSignOutFailed(true);
    }
    setView({ name: "signed-out", notice: null });
  }

  return (
    <div className="app">
      <header>
        <strong className="brand">{t("appName")}</strong>
        <div className="actions">
          {view.name === "signed-in" && view.user.name && <span className="user" dir="auto">{view.user.name}</span>}
          {showAdmin && (
            <button onClick={() => { setManaging(!managing); if (managing) void load(); }}>
              {t(managing ? "openChat" : "openAdmin")}
            </button>
          )}
          <button lang={other} onClick={() => { saveLanguage(other); setLanguage(other); }}>
            {translate(other, "languageName")}
          </button>
          {view.name === "signed-in" && <button onClick={() => void signOut()}>{t("signOut")}</button>}
        </div>
      </header>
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
      {showAdmin && managing && <Admin language={language} t={t} onSessionEnded={endSession} />}
      {view.name === "signed-in" && invite === null && !(showAdmin && managing) && (
        <Chat
          children={view.children} enrollFirst={enrollFirst} language={language} t={t}
          onSessionEnded={endSession}
        />
      )}
    </div>
  );
}
