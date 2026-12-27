import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NO_MESSAGES } from "./api";
import { App } from "./App";
import { translate } from "./i18n";
import ar from "./locales/ar.json";

const CHILDREN = [{ child_id: "1", name: "Maya Fakename" }, { child_id: "2", name: "Omar Fakename" }];
const item = (class_id: number, subject: string, status: string | null = null) => ({
  class_id, subject, status, link: `https://classroom.google.com/c/FAKE${class_id}`, code: `fakecode${class_id}`,
});
let replies: Record<string, unknown>;
let calls: { key: string; body: unknown }[];

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  calls = [];
  replies = {
    "GET /me": { user_id: 1, role: "parent", name: null }, "GET /children": CHILDREN,
    "GET /children/1/classes": [item(11, "Math"), item(12, "Science")],
    "GET /children/2/classes": [], "GET /messages/status": NO_MESSAGES, "GET /teacher/conversations": [],
  };
  window.google = { accounts: { id: { initialize: vi.fn(), renderButton: vi.fn() } } };
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${path}`;
    calls.push({ key, body: init.body && JSON.parse(init.body as string) });
    const reply = key in replies ? replies[key] : { done: true };
    return typeof reply === "number" ? new Response("{}", { status: reply }) : new Response(JSON.stringify(reply));
  });
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const saved = () => calls.filter((call) => call.key.startsWith("POST")).map((call) => [call.key, call.body]);
const subject = (name: string, number: string, count = "2") =>
  screen.findByText(translate("ar", "enrollSubject", { name: "Maya", subject: name, number, count }));

test("guides a child through each subject, with the code only after the link failed", async () => {
  render(<App />);
  await press(ar.askClasses);
  await screen.findByText(ar.enrollInstall);
  await press(ar.enrollInstalled);
  await subject("Math", "1");
  const link = screen.getByRole("link", { name: translate("ar", "enrollOpen", { subject: "Math" }) });
  expect(link.getAttribute("href")).toBe("https://classroom.google.com/c/FAKE11");
  expect(link.getAttribute("rel")).toContain("noreferrer");
  await press(ar.enrollYes);

  await subject("Science", "2");
  expect(screen.queryByText("fakecode12")).toBeNull();
  await press(ar.enrollNo);
  screen.getByText("fakecode12");
  await press(ar.enrollSkip);
  await screen.findByText(translate("ar", "enrollSkipped", { name: "Maya", subjects: "Science" }));
  expect(saved()).toEqual([
    ["POST /children/1/classes/11", { status: "joined" }], ["POST /children/1/classes/12", { status: "skipped" }],
  ]);

  await press(ar.enrollRetry);
  await subject("Science", "2");
  await press(ar.enrollYes);
  await screen.findByText(translate("ar", "enrollDone", { name: "Maya" }));
  await press(translate("ar", "enrollNext", { name: "Omar" }));
  await screen.findByText(translate("ar", "enrollNone", { name: "Omar" }));
});

test("continues where the family stopped, and a typed question also starts it", async () => {
  replies["GET /children/1/classes"] = [item(11, "Math", "joined"), item(12, "Science")];
  render(<App />);
  const input = await screen.findByRole("textbox", { name: ar.inputLabel });
  fireEvent.change(input, { target: { value: "how do we join classroom for maya" } });
  fireEvent.click(screen.getByRole("button", { name: ar.send }));
  await subject("Science", "2");
  expect(screen.queryByText(ar.enrollInstall)).toBeNull();
});

test("a failed save keeps the subject, and a lost child or session is explained", async () => {
  replies["GET /children/1/classes"] = [item(11, "Math", "joined"), item(12, "Science")];
  replies["POST /children/1/classes/12"] = 500;
  render(<App />);
  await press(ar.askClasses);
  await press(ar.enrollYes);
  await screen.findByText(ar.connectionError);
  await subject("Science", "2");
  replies["POST /children/1/classes/12"] = 404;
  await press(ar.enrollYes);
  await screen.findByText(translate("ar", "childUnavailable", { name: "Maya" }));
  replies["POST /children/1/classes/12"] = 401;
  await waitFor(() => expect(screen.getByRole("button", { name: ar.enrollYes }).getAttribute("aria-disabled")).toBe("false"));
  await press(ar.enrollYes);
  await screen.findByText(ar.sessionEnded);
});

test("a failed first read can be tried again", async () => {
  const classes = replies["GET /children/1/classes"];
  replies["GET /children/1/classes"] = 500;
  render(<App />);
  await press(ar.askClasses);
  await screen.findByText(ar.connectionError);
  replies["GET /children/1/classes"] = classes;
  await press(ar.retry);
  await screen.findByText(ar.enrollInstall);
});

test("joining starts by itself after the family confirmed its children", async () => {
  window.location.hash = "#invite=fake-value";
  replies["POST /family/invitation"] = { status: "member", children: ["Maya Fakename"], seats_left: 0, attempts_left: null };
  render(<App />);
  replies["GET /messages/status"] = { ...NO_MESSAGES, teaches: true };
  await press(ar.continueToChat);
  await screen.findByText(ar.enrollInstall);
  // Returning to the chat from another page does not start it again.
  await press(ar.openMessages);
  await screen.findByText(ar.inboxNone);
  await press(ar.openChat);
  await screen.findByText(ar.greeting);
  expect(screen.queryByText(ar.enrollInstall)).toBeNull();
});
