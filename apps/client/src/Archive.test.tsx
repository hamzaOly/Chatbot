import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ArchivedWeek } from "./adminApi";
import { NO_MESSAGES, type HomeworkItem } from "./api";
import { App } from "./App";
import { formatDate, formatDay, formatDays, saveLanguage, translate } from "./i18n";
import ar from "./locales/ar.json";

const SECTIONS = [{ section_id: 3, grade: "5", section: "B" }, { section_id: 8, grade: "7", section: "A" }];
const LATEST = { first: "2027-03-07", last: "2027-03-11" };
const EARLIER = { first: "2027-02-28", last: "2027-03-04" };
const NO_POSTS: ArchivedWeek = {
  week: LATEST, lessons: [], homework: [], exams: [], announcements: [], unverified_subjects: [],
};

const post = (title: string, day: string, published = day, subjects = ["Math"]): HomeworkItem =>
  ({ title, subjects, summary_date: day, published_on: published, source_link: "https://classroom.google.com/c/1" });
const week = (section: number, { first }: { first: string }) => `/admin/archive/${section}/${first}`;

let role: string;
let replies: Record<string, unknown>;
let calls: string[];

beforeEach(() => {
  localStorage.clear();
  role = "admin";
  calls = [];
  replies = {
    "/me": () => ({ user_id: 1, role, name: null }), "/children": [], "/messages/status": NO_MESSAGES,
    "/admin/term": null, "/admin/families": [], "/admin/classes": [], "/admin/last-read": null,
    "/admin/conversations/find": { total: 0, waiting: 0, conversations: [], more: false },
    "/admin/archive": { sections: SECTIONS, weeks: [LATEST, EARLIER] },
    [week(3, LATEST)]: { ...NO_POSTS, lessons: [post("Fractions", "2027-03-09")] },
  };
  vi.stubGlobal("fetch", async (path: string) => {
    calls.push(path);
    const reply = replies[path];
    const body = await (typeof reply === "function" ? reply() : reply);
    if (body instanceof Response) return body.clone();
    return body === undefined ? new Response("{}", { status: 404 }) : new Response(JSON.stringify(body));
  });
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

async function open() {
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.openArchive }));
  return screen.findByRole<HTMLSelectElement>("combobox", { name: ar.archiveWeek });
}
const choose = (label: string, value: string | number) =>
  fireEvent.change(screen.getByRole("combobox", { name: label }), { target: { value } });
const options = (label: string) =>
  within(screen.getByRole("combobox", { name: label })).getAllByRole("option").map((item) => item.textContent);

test("only an administrator can open the archive", async () => {
  role = "parent";
  const parent = render(<App />);
  await screen.findByText(ar.noChildren);
  expect(screen.queryByRole("button", { name: ar.openArchive })).toBeNull();
  expect(calls.some((path) => path.startsWith("/admin"))).toBe(false);
  parent.unmount();

  role = "admin";
  await open();
  expect(options(ar.archiveSection)).toEqual(SECTIONS.map(({ grade, section }) =>
    translate("ar", "archiveSectionName", { grade, section })));
  expect(options(ar.archiveWeek)).toEqual([LATEST, EARLIER].map(({ first, last }) => formatDays("ar", first, last)));
  await screen.findByRole("link", { name: "Fractions" });
  expect(calls.filter((path) => path.includes("/archive"))).toEqual(["/admin/archive", week(3, LATEST)]);
});

test("a week shows lessons and homework by day, then exams and announcements", async () => {
  // The page was opened when the week had one school day. The reply has the days until now.
  replies["/admin/archive"] = { sections: SECTIONS, weeks: [{ ...LATEST, last: LATEST.first }] };
  replies[week(3, LATEST)] = {
    ...NO_POSTS,
    lessons: [post("Plants", "2027-03-12", "2027-03-12", ["Science"]), post("Fractions", "2027-03-09"),
      post("Decimals", "2027-03-07", "2027-03-05")],
    exams: [post("Unit test", "2027-03-08", "2027-03-08", ["Math", "Science"])],
    announcements: [{ ...post("Trip", "2027-03-08"), subjects: [], source_link: "javascript:alert(1)" }],
    unverified_subjects: ["Art", "Music"],
  };
  await open();
  await screen.findByText(translate("ar", "archiveCount", { count: "5" }));
  screen.getByText(translate("ar", "notChecked", { subjects: `Art${ar.listSeparator}Music` }));
  expect(screen.getAllByRole("heading", { level: 3 }).map((item) => item.textContent))
    .toEqual([ar.headingLessons, ar.headingHomework, ar.headingExams, ar.headingAnnouncements]);

  const published = (day: string) => translate("ar", "publishedOn", { date: formatDate("ar", day) });
  const day = (name: string) => `${formatDay("ar", name)}:`;
  // The day after the last school day is new. A post shows its own date only when its heading has another one.
  expect(screen.getAllByRole("list").map((list) => [list.getAttribute("aria-label"), list.textContent])).toEqual([
    [translate("ar", "newOnDay", { day: formatDay("ar", "2027-03-12") }), "Science: Plants"],
    [day("2027-03-09"), "Math: Fractions"], [day("2027-03-07"), `Math: Decimals${published("2027-03-05")}`],
    [ar.headingExams, `Math${ar.listSeparator}Science: Unit test${published("2027-03-08")}`],
    [ar.headingAnnouncements, `Trip${published("2027-03-08")}`],
  ]);
  expect(within(screen.getByRole("heading", { name: ar.headingHomework }).parentElement!).getByText(ar.archiveNone))
    .toBeTruthy();
  expect(screen.queryByRole("link", { name: "Trip" })).toBeNull();
});

test("another section or week shows its own posts, and a slow earlier reply changes nothing", async () => {
  let finish = (_: ArchivedWeek) => {};
  replies[week(3, EARLIER)] = () => new Promise((resolve) => { finish = resolve; });
  replies[week(8, EARLIER)] = { ...NO_POSTS, week: EARLIER, homework: [post("Exercises", "2027-03-01")] };
  await open();
  await screen.findByText("Fractions");
  choose(ar.archiveWeek, EARLIER.first);
  screen.getByText(ar.loading);
  expect(screen.queryByText("Fractions")).toBeNull();
  await waitFor(() => expect(calls).toContain(week(3, EARLIER)));
  choose(ar.archiveSection, 8);
  await screen.findByText("Exercises");
  finish({ ...NO_POSTS, homework: [post("Too late", "2027-03-01")] });
  await new Promise((resolve) => setTimeout(resolve));
  expect(screen.queryByText("Too late")).toBeNull();
  screen.getByText("Exercises");

  replies[week(8, LATEST)] = { ...NO_POSTS, homework: [post("Same section", "2027-03-08")] };
  choose(ar.archiveWeek, LATEST.first);
  await screen.findByText("Same section");
});

test("a week without posts, and a term without weeks, say so", async () => {
  replies[week(3, LATEST)] = { ...NO_POSTS, unverified_subjects: ["Art"] };
  await open();
  await screen.findByText(ar.archiveEmpty);
  // A subject that was not read may have posts, also in an empty week.
  screen.getByText(translate("ar", "notChecked", { subjects: "Art" }));
  expect(screen.queryByRole("heading", { level: 3 })).toBeNull();
  cleanup();

  for (const nothing of [{ sections: SECTIONS, weeks: [] }, { sections: [], weeks: [LATEST] }]) {
    replies["/admin/archive"] = nothing;
    calls = [];
    const page = render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: ar.openArchive }));
    await screen.findByText(ar.archiveNothing);
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(calls.some((path) => path.startsWith("/admin/archive/"))).toBe(false);
    page.unmount();
  }
});

test("a failed read can be tried again, and keeps the choice when it still exists", async () => {
  const posts = { ...NO_POSTS, week: EARLIER, homework: [post("Exercises", "2027-03-01")] };
  const choices = replies["/admin/archive"];
  replies["/admin/archive"] = new Response("{}", { status: 500 });
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: ar.openArchive }));
  await screen.findByText(ar.connectionError);
  replies["/admin/archive"] = choices;
  fireEvent.click(screen.getByRole("button", { name: ar.retry }));
  await screen.findByText(ar.loading);
  await screen.findByText("Fractions");

  choose(ar.archiveWeek, EARLIER.first);
  await screen.findByText(ar.connectionError);
  choose(ar.archiveWeek, LATEST.first);
  await screen.findByText("Fractions");
  expect(screen.queryByText(ar.connectionError)).toBeNull();
  choose(ar.archiveWeek, EARLIER.first);
  await screen.findByText(ar.connectionError);
  replies[week(3, EARLIER)] = posts;
  fireEvent.click(screen.getByRole("button", { name: ar.retry }));
  await screen.findByText("Exercises");
  expect(screen.queryByText(ar.connectionError)).toBeNull();

  // The section lost its classes in the meantime, so the first one is shown.
  choose(ar.archiveSection, 8);
  await screen.findByText(ar.connectionError);
  replies["/admin/archive"] = { sections: SECTIONS.slice(0, 1), weeks: [LATEST, EARLIER] };
  fireEvent.click(screen.getByRole("button", { name: ar.retry }));
  await screen.findByText("Exercises");
  expect(options(ar.archiveSection)).toHaveLength(1);

  replies[week(3, LATEST)] = new Response("{}", { status: 401 });
  choose(ar.archiveWeek, LATEST.first);
  await screen.findByText(ar.sessionEnded);
});

test("weeks are written in short in both languages", async () => {
  expect(formatDays("en", "2026-12-27", "2026-12-31").replace(/\s/g, " ")).toBe("27 – 31 December");
  expect(formatDays("en", "2027-01-31", "2027-02-04").replace(/\s/g, " ")).toBe("31 January – 4 February");
  expect(formatDays("ar", "2026-12-27", "2026-12-27")).toBe(formatDays("ar", "2026-12-27", "2026-12-31").replace("–31", ""));
  saveLanguage("en");
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Archive" }));
  await screen.findByRole("option", { name: "Grade 5, section B" });
});
