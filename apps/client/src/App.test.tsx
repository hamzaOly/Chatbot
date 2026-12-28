import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, onTestFinished, test, vi } from "vitest";
import { App } from "./App";
import { formatDate, formatDay, formatTime, translate, type TextKey } from "./i18n";
import ar from "./locales/ar.json";
import en from "./locales/en.json";
import { safeLink } from "./Posts";
import { firstName, understand, type Asked } from "./understand";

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
    exams: [], announcements: [], week: null, holiday: null, ...more,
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
    await waitFor(() => expect(shown.at(-1)).toEqual([text + answer + ar.askWeek, { block: "start" }]));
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

const NOTHING: Asked = { topics: [], week: false };

test("understands topics, names, and small talk without guessing", () => {
  const [maya, omar] = CHILDREN;
  const week = false;
  const ask = (text: string, topics: Asked["topics"] = []) => understand(text, CHILDREN, maya, { topics, week });
  const [school] = ar.vocabulary.ignored;
  const and = ar.vocabulary.prefixes[0];

  for (const text of [ar.askHomework, "What's the HOMEWORK?", ...ar.vocabulary.homework]) {
    expect(ask(text), text).toEqual({ children: [maya], topics: ["homework"], week });
  }
  for (const text of [ar.askLessons, "what did they study", ...ar.vocabulary.lessons]) {
    expect(ask(text), text).toEqual({ children: [maya], topics: ["lessons"], week });
  }
  expect(ask(`${ar.askLessons} ${ar.askHomework}`)).toEqual({ children: [maya], topics: ["lessons", "homework"], week });
  expect(ask("homework for Maya and omar")).toEqual({ children: [maya, omar], topics: ["homework"], week });
  expect(ask(`${and}Omar`, ["lessons"])).toEqual({ children: [omar], topics: ["lessons"], week });
  expect(ask("Omar")).toEqual({ reply: "whichTopic", child: omar });
  expect(ask(school)).toEqual({ reply: "notUnderstood" });
  for (const word of [...ar.vocabulary.otherDays, "yesterday"]) {
    expect(ask(`${ar.askHomework} ${word}`), word).toEqual({ reply: "onlyThisWeek" });
  }
  expect(ask(ar.vocabulary.greetings[0])).toEqual({ reply: "hello" });
  expect(ask(ar.vocabulary.thanks[0])).toEqual({ reply: "welcomeBack" });
});

test("a question that names the week asks for all of it, and for no other week", () => {
  const [maya, omar] = CHILDREN;
  const ask = (text: string, previous = NOTHING) => understand(text, CHILDREN, maya, previous);
  const homeworkOf = (child: object, week: boolean) => ({ children: [child], topics: ["homework"], week });
  for (const week of [...ar.vocabulary.week, ...en.vocabulary.week]) {
    expect(ask(`${ar.askHomework} ${week}`), week).toEqual(homeworkOf(maya, true));
    expect(ask(`homework ${week} Omar`), week).toEqual(homeworkOf(omar, true));
    // The week shows each of its days, so one may be named too.
    expect(ask(`homework ${week} ${ar.vocabulary.otherDays[0]}`), week).toEqual(homeworkOf(maya, true));
    // Without a topic it repeats the last one, or else shows both.
    expect(ask(week, { topics: ["homework"], week: false }), week).toEqual(homeworkOf(maya, true));
    expect(ask(`${week} Omar`), week).toEqual({ children: [omar], topics: ["lessons", "homework"], week: true });
    for (const other of [...ar.vocabulary.otherWeeks, ...en.vocabulary.otherWeeks]) {
      expect(ask(`homework ${week} ${other}`), other).toEqual({ reply: "onlyThisWeek" });
      expect(ask(`homework ${other}`), other).toEqual(homeworkOf(maya, false));
    }
  }
  // A name alone repeats the week, and a topic alone is about the current day.
  expect(ask("Omar", { topics: ["homework"], week: true })).toEqual(homeworkOf(omar, true));
  expect(ask("homework", { topics: ["lessons"], week: true })).toEqual(homeworkOf(maya, false));
  // The reply about other days ends with a question that works.
  for (const { onlyThisWeek } of [ar, en]) {
    expect(ask(onlyThisWeek.split(": ").at(-1)!)).toEqual(homeworkOf(maya, true));
  }
});

/** One post of an answer about a week. */
function posted(subject: string, title: string, published_on: string, summary_date = published_on) {
  return { subjects: [subject], title, source_link: null, published_on, summary_date };
}

test("a week shows its posts under their days, and names the days that can be confused", async () => {
  localStorage.setItem("al-safwa-language", "en");
  signedIn();
  const last = "Published Thursday 24 December";
  const posts = [posted("Math", "Page 45", "2026-12-24"), posted("Arabic", "Lesson seven", "2026-12-21", "2026-12-22")];
  const cases: [string, unknown[], object, string[]][] = [
    // Friday. A post says when it was published only if that was not on the day of its heading.
    ["found", [posted("Science", "Plants", "2026-12-25"), ...posts], {
      summary_date: "2026-12-25", week: { first: "2026-12-20", last: "2026-12-24" },
      exams: [posted("Math", "Exam", "2026-12-24")], announcements: [posted("Art", "Colors", "2026-12-24")],
    }, [
      "The week's homework for Maya, from Sunday 20 to Thursday 24 December:",
      "New on Friday:", "Science: Plants", "Thursday:", "Math: Page 45",
      "Tuesday:", "Arabic: Lesson sevenPublished Monday 21 December",
      "Exams:", `Math: Exam${last}`, "Teachers' announcements:", `Art: Colors${last}`,
    ]],
    ["found", posts, {
      summary_date: "2026-12-24", week: { first: "2026-12-20", last: "2026-12-23" }, holiday: "Fake feast",
    }, [
      "There is no school on Thursday 24 December: Fake feast.",
      "The week's homework for Maya, from Sunday 20 to Wednesday 23 December:",
      "New on Thursday:", "Math: Page 45", "Tuesday:", "Arabic: Lesson sevenPublished Monday 21 December",
    ]],
    // From one Sunday to the next one, which is in another month.
    ["found", [posted("Math", "New year", "2027-01-03"), posted("Math", "Old year", "2026-12-27")], {
      summary_date: "2027-01-03", week: { first: "2026-12-27", last: "2027-01-03" },
    }, [
      "The week's homework for Maya, from Sunday 27 December to Sunday 3 January:",
      "Sunday 3 January:", "Math: New year", "Sunday 27 December:", "Math: Old year",
    ]],
    // A holiday after the first day of the week.
    ["found", [posted("Math", "Only day", "2026-12-20")], {
      summary_date: "2026-12-21", week: { first: "2026-12-20", last: "2026-12-20" },
    }, ["The week's homework for Maya, Sunday 20 December:", "Sunday:", "Math: Only day"]],
    ["empty", [], { summary_date: "2026-12-25", week: { first: "2026-12-20", last: "2026-12-24" } },
      ["I found no published homework for Maya from Sunday 20 to Friday 25 December."]],
    ["partial", [], {
      summary_date: "2026-12-25", week: { first: "2026-12-20", last: "2026-12-24" }, unverified_subjects: ["Art"],
    }, [
      "I found no published homework for Maya from Sunday 20 to Friday 25 December in the subjects I could check.",
      translate("en", "notChecked", { subjects: "Art" }),
    ]],
    ["unverified", [], {
      summary_date: "2026-12-25", week: { first: "2026-12-20", last: "2026-12-24" }, unverified_subjects: ["Art"],
    }, [translate("en", "unverifiedHomework", { name: "Maya" })]],
  ];
  render(<App />);
  const button = await screen.findByRole("button", { name: en.askHomework });
  for (const [index, [status, assignments, more, lines]] of cases.entries()) {
    replies["GET /children/maya/homework"] = homework(status, assignments, more);
    fireEvent.click(button);
    await waitFor(() => expect(screen.queryByText(en.checking)).toBeNull());
    const answer = document.querySelectorAll(".turn")[index]!.querySelector(".message.assistant")!;
    expect([...answer.querySelectorAll("p, li, button")].map((line) => line.textContent)).toEqual(lines);
  }
  // In Arabic a date has a comma, which would cut the sentence.
  expect(formatDay("ar", DAY)).toBe(formatDate("ar", DAY).replace(ar.listSeparator, " "));
});

test("the button under a school day's answer shows the week of the same child and topic", async () => {
  signedIn();
  const week = { first: DAY, last: "2026-12-28" };
  replies["GET /children/maya/lessons"] = homework("empty");
  replies["GET /children/maya/homework"] = homework("no_classes");
  for (const child of ["maya", "omar"]) {
    replies[`GET /children/${child}/lessons?period=week`] = homework("found", [posted("Math", `For ${child}`, DAY)], { week });
  }
  const asked = () => calls.filter((call) => call.path.includes("/lessons")).map((call) => call.path);
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.askLessons }));
  const button = await screen.findByRole("button", { name: ar.askWeek });
  fireEvent.click(screen.getByRole("radio", { name: "Omar" }));
  fireEvent.click(button);
  fireEvent.click(button); // The first press is still being answered.
  await screen.findByText("For maya");
  screen.getByText(translate("ar", "questionLessonsWeek", { name: "Maya" }));
  expect(asked()).toEqual(["/children/maya/lessons", "/children/maya/lessons?period=week"]);
  write("and Omar?");
  await screen.findByText("For omar");
  expect(asked().slice(2)).toEqual(["/children/omar/lessons?period=week"]);
  write("homework Maya");
  await screen.findByText(translate("ar", "noClasses", { name: "Maya" }));
  // Neither a week's answer nor an answer without subjects has the button.
  expect(screen.getAllByRole("button", { name: ar.askWeek })).toEqual([button]);
});

test("full names, repeated family names, and two-word first names find the right child", () => {
  const [servant] = ar.vocabulary.compoundNames;
  const maya = { child_id: "1", name: "Maya Sami Omar Fakename" };
  const omar = { child_id: "2", name: "Omar Sami Omar Fakename" };
  const compound = { child_id: "3", name: `${servant} Fake Sami Omar` };
  const other = { child_id: "4", name: `${servant} Other Sami Omar` };
  const family = [maya, omar, compound, other];
  const named = (text: string) => {
    const meaning = understand(`homework ${text}`, family, maya, NOTHING);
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
