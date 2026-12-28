import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NO_MESSAGES, type Conversation, type InboxItem, type Message, type SubjectTeacher } from "./api";
import { App } from "./App";
import { formatTime, translate, type TextKey } from "./i18n";
import ar from "./locales/ar.json";
import en from "./locales/en.json";
import { understand } from "./understand";

const CHILDREN = [{ child_id: "1", name: "Maya Fakename" }, { child_id: "2", name: "Omar Fakename" }];
const MATH: SubjectTeacher = { class_id: 11, subject: "Math", teacher: "Mr Fake", active: true, started: true, unread: 1 };
const SCIENCE = { ...MATH, class_id: 12, subject: "Science", teacher: "Ms Fake", active: false, started: false, unread: 0 };
const TALK = "/children/1/teachers/11/messages";
const INBOX = "/teacher/conversations";
const TIME = "2026-12-27T11:31:00Z";
const ITEM: InboxItem = {
  conversation_id: 7, student: "Maya Fakename", grade: "5", section: "B", subject: "Math", unread: 1,
  last_text: "A question", last_from_teacher: false, last_at: TIME,
};

const message = (message_id: number, text: string, more: Partial<Message> = {}): Message =>
  ({ message_id, text, from_teacher: false, mine: false, sender: "Google Parent", sent_at: TIME, ...more });
const talk = (messages: Message[], more: Partial<Conversation> = {}): Conversation => ({
  student: "Maya Fakename", grade: "5", section: "B", subject: "Math", teacher: "Mr Fake",
  can_write: true, older_hidden: false, messages, ...more,
});

type Reply = unknown | ((body: string) => unknown);
let replies: Record<string, Reply>;
let calls: { key: string; body?: string }[];

const refused = (status: number, code?: string) =>
  new Response(JSON.stringify({ detail: code ? { code } : "No" }), { status });
const called = (key: string) => calls.filter((call) => call.key === key);
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const box = () => screen.findByRole<HTMLTextAreaElement>("textbox", { name: ar.messageLabel });
const status = (more: object) => { replies["GET /messages/status"] = { ...NO_MESSAGES, ...more }; };
const counted = (key: TextKey, count: number) =>
  `${translate("ar", key)} ${translate("ar", "newMessages", { count: String(count) })}`;

async function send(text: string) {
  fireEvent.change(await box(), { target: { value: text } });
  await press(ar.send);
}

/** Show or hide the page as a phone does, which starts a new request when it is shown. */
function show(visible: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, value: !visible });
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  calls = [];
  replies = {
    "GET /me": { user_id: 1, role: "parent", name: null }, "GET /children": CHILDREN,
    "GET /messages/status": { ...NO_MESSAGES, unread_by_child: { 1: 1 } },
    "GET /children/1/teachers": [MATH, SCIENCE], "GET /children/2/teachers": [],
    [`GET ${TALK}`]: talk([
      message(1, "A question", { mine: true }), message(2, "From the other parent"),
      message(3, "An answer", { from_teacher: true, sender: "Mr Fake" }),
    ]),
    [`GET ${INBOX}`]: [ITEM], [`GET ${INBOX}/7`]: talk([message(1, "A question")]),
    "POST /auth/sign-out": {},
  };
  window.google = { accounts: { id: { initialize: vi.fn(), renderButton: vi.fn() } } };
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${path}`;
    calls.push({ key, body: init.body as string | undefined });
    const reply = replies[key];
    const value = typeof reply === "function" ? await reply(init.body) : reply;
    if (value instanceof Error) throw value;
    return value instanceof Response ? value.clone() : new Response(JSON.stringify(value ?? {}), { status: value ? 200 : 500 });
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(document, "hidden");
});

test("a parent chooses a subject, writes to its teacher, and returns to the same chat", async () => {
  render(<App />);
  expect(screen.queryByRole("navigation")).toBeNull();
  fireEvent.change(await screen.findByRole("textbox", { name: ar.inputLabel }), { target: { value: "hello" } });
  await press(ar.send);
  await press(counted("askTeacher", 1));

  await screen.findByRole("heading", { name: translate("ar", "teachersOf", { name: "Maya" }) });
  const inactive = await screen.findByRole<HTMLButtonElement>("button", { name: /Science/ });
  expect(inactive.disabled).toBe(true);
  expect(inactive.textContent).toContain(ar.teacherInactive);
  await press(/Math/);
  await screen.findByText("An answer");
  screen.getByRole("heading", { name: "Math · Mr Fake" });
  screen.getByText(translate("ar", "aboutChild", { name: "Maya" }));
  const log = screen.getByRole("log");
  expect(log.textContent).toContain(ar.noticeFamily);
  expect([...log.querySelectorAll("small")].map((item) => [item.textContent, item.parentElement!.className])).toEqual([
    [`${ar.you} · ${formatTime("ar", TIME)}`, "message user"],
    [`${ar.sideFamily}: Google Parent · ${formatTime("ar", TIME)}`, "message user"],
    [`${ar.sideTeacher}: Mr Fake · ${formatTime("ar", TIME)}`, "message assistant"],
  ]);

  status({});
  replies[`POST ${TALK}`] = (body: string) => talk([message(4, JSON.parse(body).text, { mine: true })]);
  await send("  Thank you.\nSee you  ");
  fireEvent.click(screen.getByRole("button", { name: ar.send })); // A quick second press sends nothing.
  await waitFor(() => expect(log.querySelector(".written")!.textContent).toBe("Thank you.\nSee you"));
  expect((await box()).value).toBe("");
  expect(called(`POST ${TALK}`)).toHaveLength(1);
  // Reading and writing refresh the counts.
  await waitFor(() => expect(called("GET /messages/status").length).toBeGreaterThan(2));

  await press(ar.back);
  await screen.findByRole("button", { name: /Science/ });
  await press(ar.back);
  await screen.findByRole("button", { name: ar.askTeacher });
  screen.getByText(ar.hello);
});

test("the phone's Back button closes one view at a time", async () => {
  render(<App />);
  await press(counted("askTeacher", 1));
  await press(/Math/);
  await screen.findByText("An answer");
  window.history.back();
  await screen.findByRole("button", { name: /Science/ });
  expect(screen.queryByText("An answer")).toBeNull();
  window.history.back();
  await screen.findByRole("textbox", { name: ar.inputLabel });

  // Two quick presses on the page's own button close one view too.
  await press(counted("askTeacher", 1));
  await press(/Math/);
  await screen.findByText("An answer");
  const leave = vi.spyOn(window.history, "back");
  const back = screen.getByRole("button", { name: ar.back });
  fireEvent.click(back);
  fireEvent.click(back);
  expect(leave).toHaveBeenCalledTimes(1);
  await screen.findByRole("button", { name: /Science/ });
});

test("new messages are counted beside the child who has them", async () => {
  status({ unread_by_child: { 2: 3 } });
  replies["GET /children/2/teachers"] = [{ ...MATH, unread: 3 }];
  render(<App />);
  await screen.findByRole("button", { name: ar.askTeacher });
  const omar = screen.getByRole("radio", { name: `Omar ${translate("ar", "newMessages", { count: "3" })}` });
  screen.getByRole("radio", { name: "Maya" });
  fireEvent.click(omar);
  await press(counted("askTeacher", 3));
  await screen.findByRole("button", { name: /Math.*3/ });
});

test("the child can be changed beside the list of teachers", async () => {
  let answer: (teachers: unknown) => void = () => {};
  replies["GET /children/1/teachers"] = () => new Promise((resolve) => { answer = resolve; });
  replies["GET /children/2/teachers"] = [{ ...MATH, class_id: 21, subject: "Art" }];
  replies["GET /children/2/teachers/21/messages"] = talk([message(1, "About Omar")]);
  render(<App />);
  await press(counted("askTeacher", 1));
  await screen.findByRole("heading", { name: translate("ar", "teachersOf", { name: "Maya" }) });
  fireEvent.click(screen.getByRole("radio", { name: "Omar" }));
  await screen.findByRole("heading", { name: translate("ar", "teachersOf", { name: "Omar" }) });
  await screen.findByRole("button", { name: /Art/ });
  answer([MATH]); // The slow answer about the first child.
  await waitFor(() => expect(called("GET /children/1/teachers")).toHaveLength(1));
  await press(/Art/);
  await screen.findByText("About Omar");
  screen.getByText(translate("ar", "aboutChild", { name: "Omar" }));
  await press(ar.back);
  await screen.findByRole("button", { name: /Art/ });
  expect(screen.queryByRole("button", { name: /Math/ })).toBeNull();
  // The chat continues with the same child.
  await press(ar.back);
  await screen.findByRole("button", { name: ar.askTeacher });
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Omar" }).checked).toBe(true);
});

test("a lost answer is not sent twice, and a failed message keeps its text", async () => {
  render(<App />);
  await press(counted("askTeacher", 1));
  await press(/Math/);
  await screen.findByText("An answer");
  // The server stored the message, but the connection broke before its answer.
  replies[`POST ${TALK}`] = () => {
    replies[`GET ${TALK}`] = talk([message(3, "An answer", { from_teacher: true }), message(4, "Stored", { mine: true })]);
    return new Error("offline");
  };
  await send("Stored");
  await screen.findByText("Stored", { selector: ".written" });
  await waitFor(async () => expect((await box()).value).toBe(""));
  expect(screen.queryByText(ar.messageUnsent)).toBeNull();

  replies[`POST ${TALK}`] = new Error("offline");
  await send("Stored"); // The same words again are a new message, and this one did not arrive.
  await screen.findByText(ar.messageUnsent);
  expect((await box()).value).toBe("Stored");
  replies[`POST ${TALK}`] = refused(409, "too_many_messages");
  await press(ar.send);
  await screen.findByText(ar.error_too_many_messages);

  // Unsent text is still there after going back, and not after the session ends.
  await press(ar.back);
  await press(/Math/);
  expect((await box()).value).toBe("Stored");
  replies[`POST ${TALK}`] = refused(401);
  await press(ar.send);
  await screen.findByText(ar.sessionEnded);
  cleanup();
  render(<App />);
  await press(counted("askTeacher", 1));
  await press(/Math/);
  expect((await box()).value).toBe("");
});

test("a conversation without an active teacher can be read but not answered, and lost access hides it", async () => {
  replies["GET /children/1/teachers"] = [{ ...MATH, active: false }];
  replies[`GET ${TALK}`] = talk([message(1, "Older words", { sender: null })], { can_write: false, older_hidden: true });
  render(<App />);
  await press(counted("askTeacher", 1));
  await press(/Math/);
  await screen.findByText("Older words");
  screen.getByText(ar.olderHidden);
  screen.getByText(ar.sideFamily);
  screen.getByText(ar.error_teacher_inactive);
  expect(screen.queryByRole("textbox")).toBeNull();

  replies[`GET ${TALK}`] = refused(404);
  show(true);
  await screen.findByText(ar.conversationGone);
  expect(screen.queryByText("Older words")).toBeNull();
  replies["GET /children/1/teachers"] = refused(404);
  await press(ar.back);
  await screen.findByText(translate("ar", "childUnavailable", { name: "Maya" }));
});

test("a teacher without children sees only the inbox, and answers there", async () => {
  replies["GET /children"] = [];
  status({ teaches: true, unread_as_teacher: 1 });
  replies[`GET ${INBOX}`] = [ITEM, { ...ITEM, conversation_id: 8, student: "Omar Fakename", unread: 0, last_from_teacher: true }];
  render(<App />);
  await screen.findByRole("heading", { name: ar.openMessages });
  expect(screen.queryByRole("navigation")).toBeNull();
  const [first, second] = await screen.findAllByRole("listitem");
  expect(first!.textContent).toContain(translate("ar", "inboxClass", { grade: "5", section: "B", subject: "Math" }));
  within(first!).getByText(translate("ar", "newMessages", { count: "1" }));
  within(second!).getByText(translate("ar", "inboxAnswer", { text: "A question" }));

  await press(/^Maya/);
  await screen.findByText(ar.noticeTeacher);
  await screen.findByText(`${ar.sideFamily}: Google Parent`);
  replies[`POST ${INBOX}/7`] = talk([message(1, "A question"), message(2, "Page 45", { from_teacher: true, mine: true })]);
  await send("Page 45");
  const answer = await screen.findByText("Page 45", { selector: ".written" });
  expect(answer.parentElement!.className).toBe("message user");
  expect(called(`POST ${INBOX}/7`).map((call) => JSON.parse(call.body!))).toEqual([{ text: "Page 45" }]);
  await press(ar.back);
  await screen.findByRole("heading", { name: ar.openMessages });
});

test("a teacher with children switches between the chat and the inbox", async () => {
  status({ teaches: true, unread_as_teacher: 2 });
  render(<App />);
  await screen.findByText(ar.greeting);
  const tabs = () => within(screen.getByRole("navigation")).getAllByRole("button");
  expect(tabs().map((tab) => tab.getAttribute("aria-current"))).toEqual(["page", null]);
  await press(counted("openMessages", 2));
  await press(/^Maya/);
  await screen.findByText("A question");
  expect(tabs().map((tab) => tab.getAttribute("aria-current"))).toEqual([null, "page"]);
  await press(ar.openChat);
  await screen.findByText(ar.greeting);
});

test.each([INBOX, `${INBOX}/7`])("%s asks for a new sign-in after a long time", async (path) => {
  replies["GET /children"] = [];
  status({ teaches: true });
  replies[`GET ${path}`] = refused(403, "sign_in_again");
  render(<App />);
  if (path !== INBOX) await press(/^Maya/);
  await screen.findByText(ar.signInAgain);
  await press(ar.signInAgainButton);
  await screen.findByText(ar.welcomeTitle);
  expect(called("POST /auth/sign-out")).toHaveLength(1);
});

test("an open conversation shows new messages, and a hidden page stays quiet", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  render(<App />);
  await press(counted("askTeacher", 1));
  await press(/Math/);
  await screen.findByText("An answer");
  replies[`GET ${TALK}`] = talk([message(4, "One more", { from_teacher: true })]);
  await vi.advanceTimersByTimeAsync(15_000);
  await screen.findByText("One more");

  show(false);
  await vi.advanceTimersByTimeAsync(60_000);
  const before = calls.length;
  await vi.advanceTimersByTimeAsync(300_000);
  expect(calls.length).toBe(before);
  replies[`GET ${TALK}`] = talk([message(5, "While away", { from_teacher: true })]);
  show(true);
  await screen.findByText("While away");

  // A failure keeps what is shown, and the next answer clears the notice.
  replies[`GET ${TALK}`] = new Error("offline");
  await vi.advanceTimersByTimeAsync(15_000);
  await screen.findByText(ar.connectionError);
  screen.getByText("While away");
  // An answer from before the newest message does not take it away.
  replies[`GET ${TALK}`] = talk([message(4, "One more", { from_teacher: true })]);
  await vi.advanceTimersByTimeAsync(15_000);
  await waitFor(() => expect(screen.queryByText(ar.connectionError)).toBeNull());
  screen.getByText("While away");

  // The list behind the conversation waits until it is shown again.
  expect(called("GET /children/1/teachers")).toHaveLength(1);
  replies["GET /messages/status"] = refused(401);
  await vi.advanceTimersByTimeAsync(30_000);
  await screen.findByText(ar.sessionEnded);
});

test("a typed wish to write offers the teachers of the named child", async () => {
  const [maya, omar] = CHILDREN;
  const before = { topics: ["homework" as const], week: false };
  for (const word of [...ar.vocabulary.teachers, ...en.vocabulary.teachers]) {
    expect(understand(word, CHILDREN, maya!, before), word).toEqual({ write: maya });
    expect(understand(`${word} omar`, CHILDREN, maya!, before), word).toEqual({ write: omar });
    expect(understand(`${ar.vocabulary.homework[0]} ${word}`, CHILDREN, maya!, before), word).toEqual(
      { children: [maya], topics: ["homework"], week: false });
  }
  render(<App />);
  fireEvent.change(await screen.findByRole("textbox", { name: ar.inputLabel }), { target: { value: "message Omar's teacher" } });
  await press(ar.send);
  await screen.findByText(translate("ar", "offerTeacher", { name: "Omar" }));
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Omar" }).checked).toBe(true);
  fireEvent.click(within(screen.getByRole("log")).getByRole("button", { name: ar.askTeacher }));
  await screen.findByText(translate("ar", "teachersNone", { name: "Omar" }));
});
