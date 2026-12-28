import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NO_MESSAGES, type Conversation, type SubjectTeacher } from "./api";
import { App } from "./App";
import ar from "./locales/ar.json";
import en from "./locales/en.json";
import { forgetDrafts } from "./Messages";

const files = (script: string, style: string) =>
  `<script type="module" crossorigin src="/assets/index-${script}.js"></script>
   <link rel="stylesheet" crossorigin href="/assets/index-${style}.css">`;
/** The site's page as the server sends it. Every build names its files anew. */
const build = (script: string, style = script) =>
  new Response(`<!doctype html><title>Al Safwa</title>${files(script, style)}<div id="root"></div>`);

const MATH: SubjectTeacher = { class_id: 11, subject: "Math", teacher: "Mr Fake", active: true, started: false, unread: 0 };
const TALK: Conversation = {
  student: "Maya Fakename", grade: "5", section: "B", subject: "Math", teacher: "Mr Fake",
  can_write: true, older_hidden: false, messages: [],
};

let sendPage: () => Response;
let checks: number;
let replies: Record<string, unknown>;
const reload = vi.fn();

/** Let time pass, and let the page show what came of it. */
const pass = (seconds: number) => act(async () => { await vi.advanceTimersByTimeAsync(seconds * 1000); });
const press = async (name: string | RegExp) => fireEvent.click(await screen.findByRole("button", { name }));
const offer = (text = ar.newVersion) => screen.queryByText(text);

function show(visible: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, value: !visible });
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  localStorage.clear();
  sessionStorage.clear();
  document.head.innerHTML = files("one", "one");
  sendPage = () => build("one");
  checks = 0;
  replies = {};
  reload.mockClear();
  vi.stubGlobal("location", { hash: "", pathname: "/", search: "", reload });
  vi.stubGlobal("confirm", vi.fn());
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    if (path === "/") {
      checks += 1;
      // Unless the page asks it not to, a browser may answer from its own copy.
      return init.cache === "no-cache" ? sendPage() : build("one");
    }
    return new Response(JSON.stringify(replies[path] ?? {}), { status: replies[path] ? 200 : 401 });
  });
});

afterEach(() => {
  cleanup();
  forgetDrafts();
  show(true);
  document.head.innerHTML = "";
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("an open page offers a newer version, and loads it only when the reader asks", async () => {
  render(<App />);
  await screen.findByText(ar.welcomeTitle);
  await pass(60);
  expect(checks).toBe(1);
  expect(offer()).toBeNull();

  sendPage = () => build("two", "one"); // Most updates change only the code.
  await pass(60);
  expect(offer()).not.toBeNull();
  await press(en.languageName);
  expect(offer(en.newVersion)).not.toBeNull();
  expect(reload).not.toHaveBeenCalled();
  await press(en.update);
  expect(reload).toHaveBeenCalledTimes(1);
  expect(window.confirm).not.toHaveBeenCalled();
});

test("a hidden page does not check, and a page that is shown again checks at once", async () => {
  render(<App />);
  await screen.findByText(ar.welcomeTitle);
  show(false);
  sendPage = () => build("two");
  await pass(600);
  expect(checks).toBe(0);
  show(true);
  await screen.findByText(ar.newVersion);
});

test("a failed check and a page that is not the site's offer nothing, and the checks go on", async () => {
  render(<App />);
  await screen.findByText(ar.welcomeTitle);
  const answers = [
    () => new Response(files("two", "two"), { status: 503 }),
    () => { throw new Error("offline"); },
    () => new Response("<title>Fake Wi-Fi sign-in</title><script src='https://wifi.example.test/two.js'></script>"),
  ];
  for (const [index, answer] of answers.entries()) {
    sendPage = answer;
    await pass(60);
    expect(checks).toBe(index + 1);
    expect(offer()).toBeNull();
  }
  // A build that changes only the styles is a newer version too.
  sendPage = () => build("one", "two");
  await pass(60);
  expect(offer()).not.toBeNull();
});

test("an update asks before it erases a message that was not sent", async () => {
  replies = {
    "/me": { user_id: 1, role: "parent", name: null }, "/children": [{ child_id: "1", name: "Maya Fakename" }],
    "/messages/status": NO_MESSAGES, "/children/1/teachers": [MATH], "/children/1/teachers/11/messages": TALK,
  };
  render(<App />);
  await press(ar.askTeacher);
  await press(/Math/);
  const box = await screen.findByRole<HTMLTextAreaElement>("textbox", { name: ar.messageLabel });
  sendPage = () => build("two");
  await pass(60);

  fireEvent.change(box, { target: { value: "A long question" } });
  vi.mocked(window.confirm).mockReturnValue(false);
  await press(ar.update);
  expect(window.confirm).toHaveBeenCalledExactlyOnceWith(ar.confirmUpdate);
  expect(reload).not.toHaveBeenCalled();
  expect(box.value).toBe("A long question");
  vi.mocked(window.confirm).mockReturnValue(true);
  await press(ar.update);
  expect(reload).toHaveBeenCalledTimes(1);

  fireEvent.change(box, { target: { value: " \n" } });
  await press(ar.update);
  expect(window.confirm).toHaveBeenCalledTimes(2);
  expect(reload).toHaveBeenCalledTimes(2);
});
