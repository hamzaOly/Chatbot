import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { loadGoogle } from "./google";
import type { Language, TextKey } from "./i18n";

// The server accepts a nonce for 10 minutes. Replace it before it expires.
const NONCE_REFRESH_MS = 9 * 60 * 1000;

interface Props {
  language: Language;
  notice: TextKey | null;
  invited: boolean;
  t: (key: TextKey) => string;
  onSignedIn: () => void;
}

export function SignIn({ language, notice, invited, t, onSignedIn }: Props) {
  const button = useRef<HTMLDivElement>(null);
  const signedIn = useRef(onSignedIn);
  signedIn.current = onSignedIn;
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<"preparing" | "ready" | "unavailable">("preparing");
  const [error, setError] = useState<TextKey | null>(null);

  useEffect(() => {
    let active = true;

    async function finish(credential: string) {
      setError(null);
      try {
        await api.signIn(credential);
        if (active) signedIn.current();
      } catch (reason) {
        if (!active) return;
        const refused = reason instanceof ApiError && reason.status === 403;
        setError(refused ? "signInRefused" : "signInFailed");
        setAttempt((value) => value + 1); // Each nonce works once.
      }
    }

    async function prepare() {
      try {
        const [google, config, { nonce }] = await Promise.all([loadGoogle(), api.config(), api.nonce()]);
        if (!active || !button.current) return;
        google.initialize({
          client_id: config.google_client_id,
          nonce,
          callback: ({ credential }) => { if (active) void finish(credential); },
        });
        button.current.replaceChildren();
        google.renderButton(button.current, { theme: "outline", size: "large", shape: "pill", locale: language });
        setState("ready");
      } catch {
        if (active) setState("unavailable");
      }
    }

    void prepare();
    const timer = window.setInterval(() => setAttempt((value) => value + 1), NONCE_REFRESH_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [language, attempt]);

  const message = error ?? notice;
  return (
    <main className="welcome">
      <h1>{t(invited ? "inviteTitle" : "welcomeTitle")}</h1>
      <p>{t(invited ? "inviteText" : "welcomeText")}</p>
      {message && <p className="notice" role="alert">{t(message)}</p>}
      <div ref={button} className="google-button" hidden={state !== "ready"} />
      {state === "preparing" && <p role="status">{t("signInPreparing")}</p>}
      {state === "unavailable" && (
        <div role="alert">
          <p>{t("signInUnavailable")}</p>
          <button className="primary" onClick={() => { setState("preparing"); setAttempt(attempt + 1); }}>
            {t("retry")}
          </button>
        </div>
      )}
    </main>
  );
}
