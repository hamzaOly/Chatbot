import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, onTestFinished, test, vi } from "vitest";
import { App } from "./App";
import { safeLink } from "./Chat";
import { formatDate, formatTime, translate, type TextKey } from "./i18n";
import ar from "./locales/ar.json";
import en from "./locales/en.json";
import { firstName, understand } from "./understand";

type Reply = { status?: number; body?: unknown } | Error;
let replies: Record<string, Reply>;
let calls: { path: string; method: string; body?: string }[];
let finishGoogle: (reply: { credential: string }) => void;
const initialize = vi.fn((options) => { finishGoogle = options.callback; });

const DAY = "2026-12-27";
const CHILDREN = [{ child_id: "maya", name: "Maya" }, { child_id: "omar", name: "Omar" }];

function signedIn() {
  replies["GET /me"] = { body: { user_id: 1, role: "parent", name: "Fake Parent" } };
  replies["GET /children"] = { body: CHILDREN };
}

function homework(status: string, assignments: unknown[] = [], more: object = {}) {
  return { body: {
    status, message: "Server text", assignments, summary_date: DAY, unverified_subjects: [], updated_at: null,
    exams: [], announcements: [], ...more,
  } };
}

beforeEach(() => {
  localStorage.clear();
  initialize.mockClear();
  calls = [];
  let nonces = 0;
  replies = {
    "GET /me": { status: 401 }, "GET /children": { status: 401 },
    "GET /client-config": { body: { google_client_id: "fake-client" } },
    "POST /auth/google": { body: {} }, "POST /auth/sign-out": { body: { count: 1 } },
  };
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    calls.push({ path, method, body: init.body as string | undefined });
    const reply = path === "/auth/nonce" ? { body: { nonce: `nonce-${++nonces}` } } : replies[`${method} ${path}`];
    if (reply instanceof Error) throw reply;
    return new Response(JSON.stringify(reply?.body ?? {}), { status: reply?.status ?? (reply ? 200 : 500) });
  });
  window.google = { accounts: { id: { initialize, renderButton: vi.fn() } } };
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function write(text: string) {
  fireEvent.change(screen.getByRole("textbox", { name: ar.inputLabel }), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: ar.send }));
}

const askButton = () => screen.findByRole("button", { name: ar.askHomework });

test("both languages have the same keys and placeholders", () => {
  expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
  const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();
  for (const key of Object.keys(en).filter((name) => name !== "vocabulary") as TextKey[]) {
    expect(placeholders(ar[key]), key).toEqual(placeholders(en[key]));
  }
});

test("starts in Arabic and remembers a switch to English", async () => {
  const first = render(<App />);
  await screen.findByText(ar.welcomeTitle);
  expect(document.documentElement).toMatchObject({ lang: "ar", dir: "rtl" });

  fireEvent.click(screen.getByRole("button", { name: en.languageName }));
  await screen.findByText(en.welcomeTitle);
  expect(document.documentElement).toMatchObject({ lang: "en", dir: "ltr" });

  first.unmount();
  render(<App />);
  await screen.findByText(en.welcomeTitle);
});

test("signs in with the server's nonce and opens the chat", async () => {
  render(<App />);
  await waitFor(() => expect(initialize).toHaveBeenCalled());
  expect(initialize.mock.lastCall![0]).toMatchObject({ client_id: "fake-client", nonce: "nonce-1" });

  signedIn();
  finishGoogle({ credential: "fake-id-token" });
  await screen.findByText(ar.greeting);
  const request = calls.find((call) => call.path === "/auth/google")!;
  expect(JSON.parse(request.body!)).toEqual({ credential: "fake-id-token", client: "web" });
  expect(JSON.stringify({ ...localStorage })).not.toContain("fake-id-token");
});

test.each([[401, "signInFailed"], [403, "signInRefused"]] as const)(
  "a %i sign-in reply shows its message and prepares a new nonce", async (status, key) => {
    replies["POST /auth/google"] = { status };
    render(<App />);
    await waitFor(() => expect(initialize).toHaveBeenCalledTimes(1));
    finishGoogle({ credential: "fake-id-token" });
    await screen.findByText(ar[key]);
    await waitFor(() => expect(initialize.mock.lastCall![0].nonce).toBe("nonce-2"));
  },
);

test("shows published homework with its date and source", async () => {
  signedIn();
  replies["GET /children/maya/homework"] = homework("found", [
    { subjects: ["Math"], title: "Equivalent fractions", source_link: "/sources/fractions", published_on: DAY },
  ]);
  render(<App />);
  fireEvent.click(await askButton());
  const link = await screen.findByRole("link", { name: "Equivalent fractions" });
  expect(link.getAttribute("href")).toBe(`${location.origin}/sources/fractions`);
  screen.getByText(translate("ar", "questionHomework", { name: "Maya" }));
  screen.getByText(translate("ar", "foundHomework", { name: "Maya", date: formatDate("ar", DAY) }));
  for (const text of ["Server text", ar.headingExams, ar.headingAnnouncements]) {
    expect(screen.queryByText(text)).toBeNull();
  }
});

test("announcements have their own headings in every answer, once for each question about a child", async () => {
  signedIn();
  const post = (title: string) => (
    { subjects: ["Math"], title, source_link: "https://classroom.google.com/c/x/p/1", published_on: DAY });
  const announced = { exams: [post("Exam tomorrow")], announcements: [post("Sports course"), post("Bring colors")] };
  replies["GET /children/maya/lessons"] = homework("empty", [], announced);
  replies["GET /children/maya/homework"] = homework("found", [post("Exercises")], announced);
  replies["GET /children/omar/homework"] = homework("empty", [], { exams: [post("Exam on Sunday")] });
  render(<App />);
  // The titles under each heading, answer by answer.
  const answers = () => screen.getAllByText(/./, { selector: ".message.assistant > p:first-child" }).slice(1)
    .map((line) => within(line.parentElement!))
    .map((answer) => [ar.headingExams, ar.headingAnnouncements].map((name) => (
      answer.queryAllByRole("list", { name }).flatMap((list) => (
        within(list).getAllByRole("link").map((link) => link.textContent))))));
  const all = [["Exam tomorrow"], ["Sports course", "Bring colors"]];

  fireEvent.click(await screen.findByRole("button", { name: ar.askLessons }));
  await screen.findByText(translate("ar", "emptyLessons", { name: "Maya", date: formatDate("ar", DAY) }));
  expect(answers()).toEqual([all]);
  fireEvent.click(await askButton());
  await screen.findByRole("link", { name: "Exercises" });
  expect(answers()).toEqual([all, all]);

  write(`${ar.askLessons} ${ar.askHomework}`);
  await waitFor(() => expect(answers()).toEqual([all, all, [[], []], all]));
  write("homework for Maya and Omar");
  await waitFor(() => expect(answers().slice(4)).toEqual([all, [["Exam on Sunday"], []]]));
  replies["GET /children/maya/homework"] = { status: 500 };
  write(`${ar.askLessons} ${ar.askHomework} Maya`);
  await waitFor(() => expect(answers().slice(6)).toEqual([all, [[], []]]));
});

test("names the subject of each post, the subjects that were not checked, and the last update", async () => {
  signedIn();
  const updated = "2026-12-27T11:31:00Z";
  const date = formatDate("ar", DAY);
  replies["GET /children/maya/homework"] = homework("found", [
    { subjects: ["Math"], title: "Exercises", source_link: "https://classroom.google.com/c/x/a/1", published_on: DAY },
    { subjects: ["Science"], title: null, source_link: null, published_on: DAY },
  ], { unverified_subjects: ["Science", "English"], updated_at: updated });
  replies["GET /children/omar/homework"] = homework("partial", [], {
    unverified_subjects: ["Art"], updated_at: updated,
    announcements: [
      { subjects: [], title: "First letter", source_link: null, published_on: DAY },
      { subjects: ["Math", "Art", "Music"], title: "Bring colors", source_link: null, published_on: DAY },
      { subjects: ["Math", "Art", "Music", "Sports"], title: "Sports day", source_link: null, published_on: DAY },
    ],
  });
  replies["GET /children/omar/lessons"] = homework("unverified", [], { unverified_subjects: ["Art", "Math"] });
  replies["GET /children/maya/lessons"] = homework("no_classes");
  render(<App />);
  fireEvent.click(await askButton());
  const [first, second] = await screen.findAllByRole("listitem");
  expect(first!.textContent).toBe(`Math: Exercises${translate("ar", "publishedOn", { date })}`);
  expect(second!.textContent).toBe(`Science: ${ar.untitledPost}${translate("ar", "publishedOn", { date })}`);
  expect(within(second!).queryByRole("link")).toBeNull();
  screen.getByText(translate("ar", "notChecked", { subjects: `Science${ar.listSeparator}English` }));
  screen.getByText(translate("ar", "updatedAt", { time: formatTime("ar", updated) }));
  expect(formatTime("en", updated)).toContain("14:31");

  fireEvent.click(screen.getByRole("radio", { name: "Omar" }));
  fireEvent.click(await askButton());
  await screen.findByText(translate("ar", "partialHomework", { name: "Omar", date }));
  // A class for every subject does not name one, and an announcement can have many.
  const { listSeparator: comma, severalSubjects } = ar;
  expect(screen.getAllByRole("listitem").slice(-3).map((item) => item.textContent)).toEqual([
    "First letter", `Math${comma}Art${comma}Music: Bring colors`, `${severalSubjects}: Sports day`,
  ].map((line) => line + translate("ar", "publishedOn", { date })));
  screen.getByText(translate("ar", "notChecked", { subjects: "Art" }));
  fireEvent.click(screen.getByRole("button", { name: ar.askLessons }));
  await screen.findByText(translate("ar", "unverifiedLessons", { name: "Omar" }));
  expect(screen.queryByText(translate("ar", "notChecked", { subjects: `Art${ar.listSeparator}Math` }))).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: "Maya" }));
  fireEvent.click(screen.getByRole("button", { name: ar.askLessons }));
  await screen.findByText(translate("ar", "noClasses", { name: "Maya" }));
});

test("keeps an empty result and a failed check distinct for the selected child", async () => {
  signedIn();
  replies["GET /children/maya/homework"] = homework("empty");
  replies["GET /children/omar/homework"] = homework("unverified");
  render(<App />);
  fireEvent.click(await askButton());
  await screen.findByText(translate("ar", "emptyHomework", { name: "Maya", date: formatDate("ar", DAY) }));
  fireEvent.click(screen.getByRole("radio", { name: "Omar" }));
  fireEvent.click(await askButton());
  await screen.findByText(translate("ar", "unverifiedHomework", { name: "Omar" }));
});

test.each([
  [{ status: 404 }, "childUnavailable"], [{ status: 500 }, "connectionError"],
  [new Error("offline"), "connectionError"],
] as const)("explains a failed homework request: %o", async (reply, key) => {
  signedIn();
  replies["GET /children/maya/homework"] = reply;
  render(<App />);
  fireEvent.click(await askButton());
  await screen.findByText(translate("ar", key, { name: "Maya" }));
});

test("an ended session returns to sign-in and clears the conversation", async () => {
  signedIn();
  replies["GET /children/maya/homework"] = { status: 401 };
  render(<App />);
  fireEvent.click(await askButton());
  await screen.findByText(ar.sessionEnded);
  expect(screen.queryByRole("log")).toBeNull();
});

test("sign-out leaves the chat only when the session really ended", async () => {
  signedIn();
  replies["POST /auth/sign-out"] = { status: 500 };
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.signOut }));
  await screen.findByText(ar.signOutFailed);
  screen.getByRole("log");

  replies["POST /auth/sign-out"] = { body: { count: 1 } };
  fireEvent.click(screen.getByRole("button", { name: ar.signOut }));
  await screen.findByText(ar.welcomeTitle);
  expect(screen.queryByRole("log")).toBeNull();
});

test("a parent without linked children sees what to do", async () => {
  signedIn();
  replies["GET /children"] = { body: [] };
  render(<App />);
  await screen.findByText(ar.noChildren);
  expect(screen.queryByRole("button", { name: ar.askHomework })).toBeNull();
});

test("a server failure at startup offers a retry", async () => {
  replies["GET /me"] = new Error("offline");
  render(<App />);
  const retry = await screen.findByRole("button", { name: ar.retry });
  signedIn();
  fireEvent.click(retry);
  await screen.findByText(ar.greeting);
});

test("links reject script addresses and plain HTTP sites", () => {
  expect(safeLink("https://classroom.google.com/c/1")).toBe("https://classroom.google.com/c/1");
  expect(safeLink("javascript:alert(1)")).toBeUndefined();
  expect(safeLink("http://example.test/")).toBeUndefined();
});

test("the lessons button asks for lessons, not homework", async () => {
  signedIn();
  replies["GET /children/maya/lessons"] = homework("found", [
    { subjects: ["Math"], title: "Mathematics: Fractions", source_link: "/sources/lesson-fractions", published_on: DAY },
  ]);
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.askLessons }));
  await screen.findByRole("link", { name: "Mathematics: Fractions" });
  screen.getByText(translate("ar", "foundLessons", { name: "Maya", date: formatDate("ar", DAY) }));
  expect(calls.some((call) => call.path.endsWith("/homework"))).toBe(false);
});

test("an answer is shown from its question on, because it can be taller than the screen", async () => {
  signedIn();
  replies["GET /children/maya/homework"] = homework("empty");
  const shown: [string, unknown][] = [];
  Element.prototype.scrollIntoView = function (options) { shown.push([this.textContent, options]); };
  onTestFinished(() => { delete (Element.prototype as Partial<Element>).scrollIntoView; });
  render(<App />);
  await askButton();
  expect(shown).toEqual([]);
  for (const text of ["first homework", "second homework"]) {
    write(text);
    const answer = translate("ar", "emptyHomework", { name: "Maya", date: formatDate("ar", DAY) });
    await waitFor(() => expect(shown.at(-1)).toEqual([text + answer, { block: "start" }]));
  }
});

test("a typed conversation follows the child and topic, and its text stays in the browser", async () => {
  signedIn();
  for (const child of ["maya", "omar"]) replies[`GET /children/${child}/homework`] = homework("empty");
  render(<App />);
  await askButton();
  write(ar.askHomework);
  await screen.findByText(translate("ar", "emptyHomework", { name: "Maya", date: formatDate("ar", DAY) }));
  write("and Omar?");
  await screen.findByText(translate("ar", "emptyHomework", { name: "Omar", date: formatDate("ar", DAY) }));
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Omar" }).checked).toBe(true);
  const before = calls.length;
  write("private words");
  await screen.findByText(ar.notUnderstood);
  expect(calls.length).toBe(before);
  expect(JSON.stringify(calls)).not.toContain("and Omar");
});

test("understands topics, names, and small talk without guessing", () => {
  const [maya, omar] = CHILDREN;
  const ask = (text: string, previous: ("homework" | "lessons")[] = []) => understand(text, CHILDREN, maya, previous);
  const [school] = ar.vocabulary.ignored;
  const and = ar.vocabulary.prefixes[0];

  for (const text of [ar.askHomework, "What's the HOMEWORK?", ...ar.vocabulary.homework]) {
    expect(ask(text), text).toEqual({ children: [maya], topics: ["homework"] });
  }
  for (const text of [ar.askLessons, "what did they study", ...ar.vocabulary.lessons]) {
    expect(ask(text), text).toEqual({ children: [maya], topics: ["lessons"] });
  }
  expect(ask(`${ar.askLessons} ${ar.askHomework}`)).toEqual({ children: [maya], topics: ["lessons", "homework"] });
  expect(ask("homework for Maya and omar")).toEqual({ children: [maya, omar], topics: ["homework"] });
  expect(ask(`${and}Omar`, ["lessons"])).toEqual({ children: [omar], topics: ["lessons"] });
  expect(ask("Omar")).toEqual({ reply: "whichTopic", child: omar });
  expect(ask(school)).toEqual({ reply: "notUnderstood" });
  for (const word of [...ar.vocabulary.otherDays, "yesterday"]) {
    expect(ask(`${ar.askHomework} ${word}`), word).toEqual({ reply: "onlyCurrentDay" });
  }
  expect(ask(ar.vocabulary.greetings[0])).toEqual({ reply: "hello" });
  expect(ask(ar.vocabulary.thanks[0])).toEqual({ reply: "welcomeBack" });
});

test("full names, repeated family names, and two-word first names find the right child", () => {
  const [servant] = ar.vocabulary.compoundNames;
  const maya = { child_id: "1", name: "Maya Sami Omar Fakename" };
  const omar = { child_id: "2", name: "Omar Sami Omar Fakename" };
  const compound = { child_id: "3", name: `${servant} Fake Sami Omar` };
  const other = { child_id: "4", name: `${servant} Other Sami Omar` };
  const family = [maya, omar, compound, other];
  const named = (text: string) => {
    const meaning = understand(`homework ${text}`, family, maya, []);
    return "children" in meaning ? meaning.children : [];
  };
  expect(named("omar")).toEqual([omar]);
  expect(named("Maya Sami Omar Fakename")).toEqual([maya]);
  expect(named(`${servant}Fake`)).toEqual([compound]);
  expect(named(`${servant} other`)).toEqual([other]);
  expect(firstName(compound.name)).toBe(`${servant} Fake`);
  expect(firstName(maya.name)).toBe("Maya");
});

test("shows first names, and a name alone selects the child and asks for the topic", async () => {
  signedIn();
  replies["GET /children"] = {
    body: [{ child_id: "maya", name: "Maya Sami Fake Name" }, { child_id: "omar", name: "Omar Sami Fake Name" }],
  };
  replies["GET /children/omar/homework"] = homework("empty");
  render(<App />);
  await askButton();
  write("Omar Sami Fake Name");
  await screen.findByText(ar.whichTopic);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Omar" }).checked).toBe(true);
  write("homework");
  await screen.findByText(translate("ar", "emptyHomework", { name: "Omar", date: formatDate("ar", DAY) }));
});
