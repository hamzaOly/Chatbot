import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type InvitationReply } from "./api";
import type { TextKey } from "./i18n";

interface Step { name: string | null; reply: InvitationReply | "connectionError" | null }

interface Props {
  invite: string;
  t: (key: TextKey, values?: Record<string, string>) => string;
  onFinished: () => void;
  onSessionEnded: () => void;
}

const STATUS_TEXT = {
  invalid: "inviteInvalid", locked: "inviteLocked", accounts_full: "inviteAccountsFull",
  first_child: "inviteFirstChild", known_child: "inviteKnownChild", member: "inviteMember",
  not_matched: "inviteNotMatched", seats_full: "inviteSeatsFull",
} as const satisfies Record<InvitationReply["status"], TextKey>;

/** The family invitation as a conversation: type a child's full name, and see who is confirmed. */
export function Invitation({ invite, t, onFinished, onSessionEnded }: Props) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const sessionEnded = useRef(onSessionEnded);
  sessionEnded.current = onSessionEnded;

  const read = useCallback(async (request: Promise<InvitationReply>) => {
    try {
      return await request;
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) {
        sessionEnded.current();
        return null;
      }
      return "connectionError" as const;
    }
  }, []);

  useEffect(() => {
    let active = true;
    void read(api.invitation(invite)).then((reply) => {
      if (active && reply) setSteps([{ name: null, reply }]);
    });
    return () => { active = false; };
  }, [invite, read]);

  useEffect(() => { end.current?.scrollIntoView?.({ block: "end" }); }, [steps]);

  const last = steps.at(-1)?.reply ?? null;
  const known = steps.map((step) => step.reply).filter((reply) => reply !== null && reply !== "connectionError");
  const current = known.at(-1);
  const children = current?.children ?? [];
  const blocked = !current || ["invalid", "locked", "accounts_full", "seats_full"].includes(current.status);
  const canType = !blocked && !(current.status === "member" && current.seats_left === 0);
  const busy = steps.length === 0 || last === null;

  async function send() {
    const name = draft.trim();
    if (!name || busy) return;
    setDraft("");
    setSteps((all) => [...all, { name, reply: null }]);
    const reply = await read(api.familyName(invite, name));
    if (reply) setSteps((all) => [...all.slice(0, -1), { name, reply }]);
  }

  async function retry() {
    setSteps([]);
    const reply = await read(api.invitation(invite));
    if (reply) setSteps([{ name: null, reply }]);
  }

  function answer(reply: Step["reply"]) {
    if (reply === null) return <p>{t("inviteChecking")}</p>;
    if (reply === "connectionError") return <p>{t("connectionError")}</p>;
    return (
      <>
        <p>{t(STATUS_TEXT[reply.status], { left: String(reply.attempts_left ?? 0) })}</p>
        {reply.status === "member" && (
          <>
            <ul>{reply.children.map((name) => <li key={name} dir="auto">{name}</li>)}</ul>
            <p>{t(reply.seats_left ? "inviteAddMore" : "inviteComplete", { count: String(reply.seats_left) })}</p>
          </>
        )}
      </>
    );
  }

  return (
    <main className="chat">
      <div className="messages" role="log" aria-label={t("chatLabel")}>
        {steps.length === 0 && <div className="message assistant"><p>{t("inviteChecking")}</p></div>}
        {steps.map((step, index) => (
          <div className="turn" key={index}>
            {step.name && <div className="message user"><p dir="auto">{step.name}</p></div>}
            <div className="message assistant">{answer(step.reply)}</div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={(event) => { event.preventDefault(); void send(); }}>
        {canType && (
          <div className="write">
            <input
              type="text" value={draft} maxLength={200} autoComplete="off" dir={draft ? "auto" : undefined}
              aria-label={t("fullName")} placeholder={t("fullName")}
              onChange={(event) => setDraft(event.target.value)}
            />
            <button className="primary" type="submit" aria-disabled={busy || !draft.trim()}>{t("send")}</button>
          </div>
        )}
        {!current && last === "connectionError" && (
          <button type="button" className="primary" onClick={() => void retry()}>{t("retry")}</button>
        )}
        {(children.length > 0 || (current && blocked)) && (
          <button type="button" onClick={onFinished}>{t("continueToChat")}</button>
        )}
      </form>
    </main>
  );
}
