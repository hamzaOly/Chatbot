import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";
import { NO_MESSAGES, type InvitationReply } from "./api";
import { translate } from "./i18n";
import ar from "./locales/ar.json";

const MAYA = "Maya Sami Omar Fakename";
let signedIn: boolean;
let role: string;
let queue: (Partial<InvitationReply> | number)[];
let bodies: { path: string; body: unknown }[];

const reply = (status: InvitationReply["status"], more: Partial<InvitationReply> = {}): InvitationReply =>
  ({ status, children: [], seats_left: 0, attempts_left: null, ...more });

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  signedIn = true;
  role = "parent";
  queue = [];
  bodies = [];
  window.google = { accounts: { id: { initialize: vi.fn(), renderButton: vi.fn() } } };
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    if (path.startsWith("/family/")) {
      bodies.push({ path, body: JSON.parse(init.body as string) });
      const next = queue.shift() ?? 500;
      return new Response(JSON.stringify(next), { status: typeof next === "number" ? next : 200 });
    }
    if (path === "/me") return new Response(JSON.stringify({ user_id: 1, role, name: null }), { status: signedIn ? 200 : 401 });
    if (path === "/messages/status") return new Response(JSON.stringify(NO_MESSAGES));
    return new Response(path === "/children" ? "[]" : "{}", { status: 200 });
  });
  window.history.replaceState(null, "", "/#invite=fake-token");
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });

function write(text: string) {
  fireEvent.change(screen.getByRole("textbox", { name: ar.fullName }), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: ar.send }));
}

test("a signed-out visitor sees the invitation welcome, and the link leaves the address bar", async () => {
  signedIn = false;
  render(<App />);
  await screen.findByText(ar.inviteTitle);
  expect(window.location.hash).toBe("");
  expect(bodies).toEqual([]);
});

test("confirms a child by full name, then opens the chat and forgets the link", async () => {
  queue = [reply("first_child"), reply("not_matched", { attempts_left: 2 }), reply("member", { children: [MAYA] })];
  render(<App />);
  await screen.findByText(ar.inviteFirstChild);
  write("Maya");
  await screen.findByText(translate("ar", "inviteNotMatched", { left: "2" }));
  write(MAYA);
  await screen.findByText(ar.inviteComplete);
  expect(screen.getByRole("listitem").textContent).toBe(MAYA);
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(bodies.at(-1)).toEqual({ path: "/family/name", body: { invite: "fake-token", name: MAYA } });

  fireEvent.click(screen.getByRole("button", { name: ar.continueToChat }));
  await screen.findByText(ar.noChildren);
  expect(sessionStorage.length).toBe(0);
});

test("an administrator who confirmed their own children continues to the chat, not the dashboard", async () => {
  role = "admin";
  queue = [reply("member", { children: [MAYA] })];
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.continueToChat }));
  await screen.findByText(ar.noChildren);
  expect(screen.getByRole("button", { name: ar.openChat }).getAttribute("aria-current")).toBe("page");
});

test.each([
  ["invalid", "inviteInvalid"], ["locked", "inviteLocked"], ["accounts_full", "inviteAccountsFull"],
] as const)("a link that is %s explains what to do and takes no names", async (status, key) => {
  queue = [reply(status)];
  render(<App />);
  await screen.findByText(ar[key]);
  expect(screen.queryByRole("textbox")).toBeNull();
});

test("a second member is asked for a confirmed child, without seeing any name", async () => {
  queue = [reply("known_child")];
  render(<App />);
  await screen.findByText(ar.inviteKnownChild);
  expect(screen.queryByRole("listitem")).toBeNull();
});

test("a member with free places can add another child", async () => {
  queue = [reply("member", { children: [MAYA], seats_left: 1 })];
  render(<App />);
  await screen.findByText(translate("ar", "inviteAddMore", { count: "1" }));
  screen.getByRole("textbox", { name: ar.fullName });
  screen.getByRole("button", { name: ar.continueToChat });
});

test("a connection failure can be retried and an ended session returns to sign-in", async () => {
  queue = [500, reply("first_child"), 401];
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.retry }));
  await screen.findByText(ar.inviteFirstChild);
  write(MAYA);
  await screen.findByText(ar.sessionEnded);
  screen.getByText(ar.inviteTitle);
});

test("a link opened in a tab that already shows the chat starts the invitation", async () => {
  window.history.replaceState(null, "", "/");
  render(<App />);
  await screen.findByText(ar.noChildren);
  queue = [reply("first_child")];
  window.location.hash = "#invite=other-token";
  await screen.findByText(ar.inviteFirstChild);
  await waitFor(() => expect(bodies).toEqual([{ path: "/family/invitation", body: { invite: "other-token" } }]));
});
