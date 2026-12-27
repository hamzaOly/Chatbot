import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type Child, type ChildClass, type Progress } from "./api";
import type { TextKey } from "./i18n";

const APP_LINKS = {
  installAndroid: "https://play.google.com/store/apps/details?id=com.google.android.apps.classroom",
  installApple: "https://apps.apple.com/app/google-classroom/id924620788",
} as const satisfies Partial<Record<TextKey, string>>;

interface Props {
  child: Child;
  name: string;
  /** The next child in the family, offered when this one is finished. */
  next: { child: Child; name: string } | null;
  busy: boolean;
  t: (key: TextKey, values?: Record<string, string>) => string;
  onLessons: (child: Child) => void;
  onNext: (child: Child) => void;
  onSessionEnded: () => void;
}

/** Joining a child's Classroom classes, one subject at a time. The family's answers are kept on the server. */
export function Enrollment({ child, name, next, busy, t, onLessons, onNext, onSessionEnded }: Props) {
  const [classes, setClasses] = useState<ChildClass[] | null>(null);
  const [failed, setFailed] = useState<TextKey | null>(null);
  const [installed, setInstalled] = useState(false);
  const [showCode, setShowCode] = useState(false);
  const [saving, setSaving] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const sessionEnded = useRef(onSessionEnded);
  sessionEnded.current = onSessionEnded;

  const fail = useCallback((reason: unknown) => {
    const status = reason instanceof ApiError ? reason.status : 0;
    if (status === 401) sessionEnded.current();
    else setFailed(status === 404 ? "childUnavailable" : "connectionError");
  }, []);

  const load = useCallback(async () => {
    setFailed(null);
    try {
      const found = await api.classes(child.child_id);
      setClasses(found);
      // Someone in the family already answered, so the app question is not needed again.
      if (found.some((item) => item.status)) setInstalled(true);
    } catch (reason) {
      fail(reason);
    }
  }, [child.child_id, fail]);

  useEffect(() => { void load(); }, [load]);

  const index = classes?.findIndex((item) => item.status === null) ?? -1;
  useEffect(() => { box.current?.scrollIntoView?.({ block: "nearest" }); }, [classes, index, installed, showCode]);

  async function answer(item: ChildClass, status: Progress) {
    if (saving) return;
    setSaving(true);
    setFailed(null);
    try {
      await api.setClass(child.child_id, item.class_id, status);
      setClasses((all) => all!.map((other) => (other === item ? { ...item, status } : other)));
      setShowCode(false);
    } catch (reason) {
      fail(reason);
    } finally {
      setSaving(false);
    }
  }

  /** Ask again about the skipped subjects. The server keeps them skipped until a new answer. */
  const retrySkipped = () =>
    setClasses((all) => all!.map((item) => (item.status === "skipped" ? { ...item, status: null } : item)));

  function content() {
    if (!classes) {
      if (!failed) return <p>{t("enrollLoading")}</p>;
      return <button onClick={() => void load()}>{t("retry")}</button>;
    }
    const item = classes[index];
    if (item && !installed) {
      return (
        <>
          <p>{t("enrollStart", { name, count: String(classes.length) })}</p>
          <p>{t("enrollInstall")}</p>
          <ul>
            {(["installAndroid", "installApple"] as const).map((key) => (
              <li key={key}><a href={APP_LINKS[key]} target="_blank" rel="noopener noreferrer">{t(key)}</a></li>
            ))}
          </ul>
          <div className="choices">
            <button className="primary" onClick={() => setInstalled(true)}>{t("enrollInstalled")}</button>
          </div>
        </>
      );
    }
    if (item) {
      return (
        <>
          <p>{t("enrollSubject", { name, subject: item.subject, number: String(index + 1), count: String(classes.length) })}</p>
          <p><a href={item.link} target="_blank" rel="noopener noreferrer">{t("enrollOpen", { subject: item.subject })}</a></p>
          {showCode && (
            <>
              <p>{t("enrollCode")}</p>
              <p><code dir="ltr">{item.code}</code></p>
            </>
          )}
          <p>{t("enrollAsk", { subject: item.subject })}</p>
          <div className="choices">
            <button className="primary" aria-disabled={saving} onClick={() => void answer(item, "joined")}>{t("enrollYes")}</button>
            {showCode
              ? <button aria-disabled={saving} onClick={() => void answer(item, "skipped")}>{t("enrollSkip")}</button>
              : <button onClick={() => setShowCode(true)}>{t("enrollNo")}</button>}
          </div>
        </>
      );
    }
    const skipped = classes.filter((other) => other.status === "skipped").map((other) => other.subject);
    return (
      <>
        <p>{t(!classes.length ? "enrollNone" : skipped.length ? "enrollSkipped" : "enrollDone",
          { name, subjects: skipped.join(t("listSeparator")) })}</p>
        <div className="choices">
          {skipped.length > 0 && <button onClick={retrySkipped}>{t("enrollRetry")}</button>}
          {next && <button aria-disabled={busy} onClick={() => { if (!busy) onNext(next.child); }}>
            {t("enrollNext", { name: next.name })}</button>}
          <button aria-disabled={busy} onClick={() => { if (!busy) onLessons(child); }}>{t("askLessons")}</button>
        </div>
      </>
    );
  }

  return (
    <div className="enrollment" ref={box}>
      {content()}
      {failed && <p role="alert">{t(failed, { name })}</p>}
    </div>
  );
}
