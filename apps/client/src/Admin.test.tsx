import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ClassInfo, Family, StoredConversation } from "./adminApi";
import { matchesFamily, rowRanges } from "./Admin";
import { NO_MESSAGES } from "./api";
import { App } from "./App";
import { formatDate, formatTime, translate } from "./i18n";
import ar from "./locales/ar.json";

const TERM = { name: "Fake term", starts_on: "2027-01-31", ends_on: "2027-06-15",
  sections: [{ grade: "5", section: "B", students: 3 }], holidays: [] };
const FAMILY: Family = {
  family_id: 7, label: "Fake family", seats: 2, account_limit: 4, locked: false, in_current_term: true,
  children: [{ student_id: 11, name: "Maya Sami Omar Fakename", grade: "5", section: "B" }],
  members: [{ user_id: 3, email: "p***@example.test" }],
};
const CLASS: ClassInfo = {
  class_id: 1, grade: "5", section: "B", subject: "Math", joined: 0, skipped_families: [], outdated: false,
  teacher: "Fake Teacher", teacher_email: "teacher@example.test", teacher_active: true,
};
const NO_TALKS = { total: 0, waiting: 0, conversations: [], more: false };
const CHANGES = { added: 2, moved: 1, unchanged: 3, removed: 1, removed_from_families: 1 };
let role: string;
let replies: Record<string, unknown>;
let calls: { key: string; body: unknown }[];

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  role = "admin";
  calls = [];
  replies = {
    "GET /admin/term": TERM, "GET /admin/families": [FAMILY], "GET /admin/classes": [], "GET /admin/last-read": null,
    "POST /admin/conversations/find": NO_TALKS, "GET /messages/status": NO_MESSAGES,
  };
  window.google = { accounts: { id: { initialize: vi.fn(), renderButton: vi.fn() } } };
  vi.stubGlobal("confirm", vi.fn(() => true));
  vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${path}`;
    calls.push({ key, body: init.body });
    if (path === "/me") return new Response(JSON.stringify({ user_id: 1, role, name: null }));
    if (path === "/children") return new Response("[]");
    const reply = key in replies ? replies[key] : { done: true };
    if (reply instanceof Response) return reply;
    return new Response(JSON.stringify(typeof reply === "function" ? reply(init.body) : reply));
  });
});

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const called = (key: string) => calls.find((call) => call.key === key);
const refused = (code: string) => new Response(JSON.stringify({ detail: { code } }), { status: 409 });
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });

async function chooseFile() {
  const file = new File(["fake"], "list.xlsx");
  fireEvent.change(await screen.findByLabelText(ar.adminFile), { target: { files: [file] } });
  fireEvent.click(button(ar.adminCheck));
  return file;
}

test("only an administrator sees the dashboard, and can switch to the chat", async () => {
  role = "parent";
  const first = render(<App />);
  await screen.findByText(ar.noChildren);
  expect(screen.queryByRole("button", { name: ar.openAdmin })).toBeNull();
  expect(calls.some((call) => call.key.includes("/admin"))).toBe(false);
  first.unmount();

  role = "admin";
  render(<App />);
  await screen.findByRole("heading", { name: ar.adminFamilies });
  fireEvent.click(button(ar.openChat));
  await screen.findByText(ar.noChildren);
  fireEvent.click(button(ar.openAdmin));
  await screen.findByRole("heading", { name: ar.adminFamilies });
});

test("holidays are listed with their days, and one is removed only after a confirmation", async () => {
  const feast = { holiday_id: 4, name: "Fake feast", starts_on: "2027-03-09", ends_on: "2027-03-11" };
  const day = { holiday_id: 5, name: "Fake day", starts_on: "2027-05-25", ends_on: "2027-05-25" };
  replies["GET /admin/term"] = { ...TERM, holidays: [feast, day] };
  render(<App />);
  await screen.findByText(translate("ar", "adminTermDates", {
    name: feast.name, start: formatDate("ar", feast.starts_on), end: formatDate("ar", feast.ends_on),
  }));
  screen.getByText(translate("ar", "adminHolidayDay", { name: day.name, date: formatDate("ar", day.starts_on) }));
  expect(screen.queryByText(ar.adminNoHolidays)).toBeNull();

  const remove = button(`${ar.adminRemove}: ${day.name}`);
  vi.mocked(window.confirm).mockReturnValue(false);
  fireEvent.click(remove);
  expect(window.confirm).toHaveBeenLastCalledWith(ar.adminConfirmHoliday);
  expect(called("POST /admin/holidays/5/remove")).toBeUndefined();
  vi.mocked(window.confirm).mockReturnValue(true);
  replies["GET /admin/term"] = { ...TERM, holidays: [feast] };
  fireEvent.click(remove);
  await waitFor(() => expect(screen.queryByText(/Fake day/)).toBeNull());
  expect(called("POST /admin/holidays/5/remove")).toBeTruthy();
});

test("a holiday lasts one day unless its end is changed, and a refused one stays in the form", async () => {
  render(<App />);
  await screen.findByText(ar.adminNoHolidays);
  const field = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
  const fill = (label: string, value: string) => fireEvent.change(field(label), { target: { value } });
  const values = () => [ar.adminHolidayName, ar.adminHolidayFrom, ar.adminHolidayTo].map((label) => field(label).value);
  fill(ar.adminHolidayName, "Fake feast");
  for (const [label, day, end] of [
    [ar.adminHolidayFrom, "2027-03-09", "2027-03-09"], [ar.adminHolidayTo, "2027-03-11", "2027-03-11"],
    [ar.adminHolidayFrom, "2027-03-10", "2027-03-11"], [ar.adminHolidayFrom, "2027-03-14", "2027-03-14"],
    [ar.adminHolidayTo, "2027-03-16", "2027-03-16"],
  ] as const) {
    fill(label, day);
    expect(field(ar.adminHolidayTo).value).toBe(end);
  }

  replies["POST /admin/holidays"] = refused("holiday_outside_term");
  fireEvent.click(button(ar.adminAddHoliday));
  await screen.findByText(ar.error_holiday_outside_term);
  expect(values()).toEqual(["Fake feast", "2027-03-14", "2027-03-16"]);

  delete replies["POST /admin/holidays"];
  fireEvent.click(button(ar.adminAddHoliday));
  await screen.findByText(ar.adminDone);
  expect(JSON.parse(calls.filter((call) => call.key === "POST /admin/holidays").at(-1)!.body as string))
    .toEqual({ name: "Fake feast", starts_on: "2027-03-14", ends_on: "2027-03-16" });
  expect(values()).toEqual(["", "", ""]);
});

test("the list is saved only after the changes are shown and confirmed", async () => {
  replies["POST /admin/students/check"] = { problems: [], sections: TERM.sections, shared_names: 1, changes: CHANGES };
  render(<App />);
  await screen.findByLabelText(ar.adminFile);
  expect(button(ar.adminImport).disabled).toBe(true);
  expect(screen.getAllByText(ar.adminCheckFirst)).toHaveLength(2);
  const file = await chooseFile();
  await screen.findByText(translate("ar", "adminRemovedFamilies", { count: "1" }));
  screen.getByText(translate("ar", "adminChanges", { added: "2", moved: "1", unchanged: "3", removed: "1" }));
  expect(calls.some((call) => call.key.includes("/import"))).toBe(false);

  fireEvent.click(button(ar.adminImport));
  await screen.findByText(ar.adminImported);
  const saved = calls.find((call) => call.key.includes("/import"))!;
  expect(saved.key).toBe(
    "POST /admin/students/import?added=2&moved=1&unchanged=3&removed=1&removed_from_families=1");
  expect(saved.body).toBe(file);
  expect(button(ar.adminImport).disabled).toBe(true);
});

test("problem rows are listed in Arabic and cannot be saved", async () => {
  replies["POST /admin/students/check"] = {
    problems: [{ row: 3, codes: ["name_short", "grade_invalid"], same_as_row: null },
      { row: 4, codes: ["name_short"], same_as_row: null },
      { row: 9, codes: ["duplicate"], same_as_row: 4 }],
    sections: [], shared_names: 0, changes: null,
  };
  render(<App />);
  await chooseFile();
  const line = (text: string, count: string, rows: string) => translate("ar", "adminRow", { text, count, rows });
  await screen.findByText(line(ar.row_name_short, "2", "\u20663-4\u2069"));
  screen.getByText(line(ar.row_grade_invalid, "1", "3"));
  screen.getByText(line(ar.row_duplicate, "1", "9"));
  screen.getByText(ar.adminProblems);
  expect(rowRanges([2, 3, 4, 8, 10, 11])).toBe("\u20662-4\u2069, 8, \u206610-11\u2069");
  expect(button(ar.adminImport).disabled).toBe(true);
});

test("a file uploaded in the wrong section says where it belongs, and cannot be saved", async () => {
  replies["POST /admin/students/check"] = refused("class_links_file");
  replies["POST /admin/classes/check"] = refused("student_list_file");
  render(<App />);
  // The reason is beside the button of the same section, and replaces the hint to check the file.
  const section = (name: string) => within(button(name).closest("section")!);
  const file = await chooseFile();
  await section(ar.adminImport).findByText(ar.error_class_links_file);
  expect(section(ar.adminImport).queryByText(ar.adminCheckFirst)).toBeNull();
  expect(button(ar.adminImport).disabled).toBe(true);
  await waitFor(() => expect(screen.getByRole("main").getAttribute("aria-busy")).toBe("false"));
  fireEvent.change(screen.getByLabelText(ar.adminClassFile), { target: { files: [file] } });
  fireEvent.click(button(ar.adminCheckClasses));
  await section(ar.adminSaveClasses).findByText(ar.error_student_list_file);
  expect(button(ar.adminSaveClasses).disabled).toBe(true);
});

test("a new family link is shown once with a copy button", async () => {
  const writeText = vi.fn(async () => {});
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  replies["POST /admin/families"] = { family_id: 8, link: "http://localhost:8000/#invite=fake" };
  render(<App />);
  fireEvent.change(await screen.findByLabelText(ar.adminLabel), { target: { value: "New family" } });
  fireEvent.click(screen.getByRole("button", { name: ar.adminCreate, hidden: true }));
  await screen.findByDisplayValue("http://localhost:8000/#invite=fake");
  expect(JSON.parse(called("POST /admin/families")!.body as string)).toEqual(
    { seats: 1, label: "New family", student_ids: [] });
  fireEvent.click(button(ar.adminCopy));
  await screen.findByRole("button", { name: ar.adminCopied });
  expect(writeText).toHaveBeenCalledWith("http://localhost:8000/#invite=fake");
});

test("siblings are found by their father, confirmed, and linked in one step", async () => {
  const child = { student_id: 21, name: "Omar Sami Adam Fakename", grade: "7", section: "A", family_id: null };
  replies["POST /admin/fathers/find"] = [
    { father: "Sami Adam Fakename", similar: true, children: [
      child, { ...child, student_id: 22, name: "Lina Sami Adam Fakename" },
      { ...child, student_id: 23, name: "Zain Sami Adam Fakename" },
      { ...child, student_id: 24, name: "Hala Sami Adam Fakename", family_id: 4 },
    ] },
  ];
  replies["POST /admin/families"] = { family_id: 8, link: "http://localhost:8000/#invite=siblings" };
  render(<App />);
  const input = await screen.findByLabelText(ar.adminFather);
  fireEvent.change(input, { target: { value: "sami" } });
  fireEvent.click(button(ar.adminFindFather));
  await screen.findByText(ar.adminSimilar);
  expect(JSON.parse(called("POST /admin/fathers/find")!.body as string)).toEqual({ name: "sami" });
  expect(screen.getAllByRole("checkbox")).toHaveLength(3);
  fireEvent.click(screen.getByRole("checkbox", { name: /Zain/ }));
  fireEvent.click(button(translate("ar", "adminCreateSiblings", { count: "2" })));
  await screen.findByDisplayValue("http://localhost:8000/#invite=siblings");
  expect(JSON.parse(called("POST /admin/families")!.body as string)).toEqual(
    { seats: 2, label: "Sami Adam Fakename", student_ids: [21, 22] });
  expect(screen.queryByRole("checkbox")).toBeNull();
});

test("class links are saved after confirmation, and classes that failed are listed", async () => {
  replies["GET /admin/classes"] = [
    { ...CLASS, joined: 2, outdated: true },
    { ...CLASS, class_id: 2, subject: "Science", skipped_families: [4, 7], outdated: true },
  ];
  replies["POST /admin/classes/check"] = {
    problems: [{ row: 3, codes: ["code_mismatch"], same_as_row: null }], changes: null, without_teacher: null };
  render(<App />);
  await screen.findByText(translate("ar", "adminSkippedClass", { subject: "Science", grade: "5", section: "B", ids: "4, 7" }));
  screen.getByText(translate("ar", "adminClassSection", { grade: "5", section: "B", subjects: `Math (2)${ar.listSeparator}Science (0)` }));
  const file = new File(["fake"], "classes.xlsx");
  fireEvent.change(screen.getByLabelText(ar.adminClassFile), { target: { files: [file] } });
  fireEvent.click(button(ar.adminCheckClasses));
  await screen.findByText(translate("ar", "adminRow", { text: ar.row_code_mismatch, count: "1", rows: "3" }));
  expect(button(ar.adminSaveClasses).disabled).toBe(true);

  replies["POST /admin/classes/check"] = {
    problems: [], changes: { added: 1, updated: 2, unchanged: 3, removed: 4 }, without_teacher: 5 };
  await waitFor(() => expect(screen.getByRole("main").getAttribute("aria-busy")).toBe("false"));
  fireEvent.click(button(ar.adminCheckClasses));
  await screen.findByText(translate("ar", "adminClassChanges", { added: "1", updated: "2", unchanged: "3", removed: "4" }));
  screen.getByText(translate("ar", "adminFileWithoutTeacher", { count: "5" }));
  fireEvent.click(button(ar.adminSaveClasses));
  await screen.findByText(ar.adminClassesSaved);
  expect(called("POST /admin/classes/import?added=1&updated=2&unchanged=3&removed=4")!.body).toBe(file);
});

test("the last read shows its time, the classes that missed it, and what families do not see", async () => {
  replies["GET /admin/classes"] = [CLASS, { ...CLASS, class_id: 2, subject: "Science", outdated: true }];
  const first = render(<App />);
  await screen.findByText(ar.adminNeverRead);
  expect(screen.queryByText(translate("ar", "adminOutdated", { count: "1" }))).toBeNull();
  first.unmount();

  const finished = "2026-12-27T11:39:00Z";
  replies["GET /admin/last-read"] = { finished_at: finished, status: "partial", failed_accounts: [2, 4], unlinked_courses: 6 };
  const second = render(<App />);
  await screen.findByText(translate("ar", "adminLastRead", { time: formatTime("ar", finished) }));
  screen.getByText(translate("ar", "adminReadAccounts", { numbers: "2, 4" }));
  screen.getByText(translate("ar", "adminOutdated", { count: "1" }));
  screen.getByText(translate("ar", "adminClassSection", { grade: "5", section: "B", subjects: "Science" }));
  screen.getByText(translate("ar", "adminUnlinkedCourses", { count: "6" }));
  second.unmount();

  replies["GET /admin/last-read"] = { finished_at: finished, status: "failed", failed_accounts: [], unlinked_courses: 0 };
  render(<App />);
  await screen.findByText(translate("ar", "adminReadFailed", { time: formatTime("ar", finished) }));
  expect(screen.queryByText(translate("ar", "adminUnlinkedCourses", { count: "0" }))).toBeNull();
});

test("classes and teachers that families cannot write to are listed", async () => {
  const other = { ...CLASS, teacher: "", teacher_email: "other@example.test", teacher_active: false };
  replies["GET /admin/classes"] = [
    CLASS, { ...CLASS, class_id: 2, subject: "Art", teacher: "", teacher_email: "", teacher_active: false },
    { ...other, class_id: 3, subject: "Science" }, { ...other, class_id: 4, subject: "Science", grade: "7", section: "A" },
  ];
  const first = render(<App />);
  await screen.findByText(translate("ar", "adminWithoutTeacher", { count: "1" }));
  screen.getByText("Art 5 B");
  // Both classes belong to one teacher, who is counted once.
  screen.getByText(translate("ar", "adminInactiveTeachers", { count: "1" }));
  screen.getByText("other@example.test");
  screen.getByText(`Science 5 B${ar.listSeparator}Science 7 A`);
  expect(screen.queryByText("teacher@example.test")).toBeNull();
  first.unmount();

  replies["GET /admin/classes"] = [{ ...CLASS, teacher: "", teacher_email: "", teacher_active: false }];
  render(<App />);
  await screen.findByText(ar.adminNoTeachers);
  replies["POST /admin/classes/check"] = {
    problems: [], changes: { added: 0, updated: 0, unchanged: 1, removed: 0 }, without_teacher: null };
  fireEvent.change(screen.getByLabelText(ar.adminClassFile), { target: { files: [new File(["fake"], "classes.xlsx")] } });
  fireEvent.click(button(ar.adminCheckClasses));
  await screen.findByText(ar.adminFileNoTeachers);
});

test("a conversation is found by student, and opened only after a confirmation", async () => {
  const waiting: StoredConversation = {
    conversation_id: 4, student: "Maya Fakename", grade: "5", section: "B", subject: "Math", teacher: "Fake Teacher",
    messages: 3, last_at: "2027-03-01T12:00:00Z", waiting_since: "2027-03-01T09:00:00Z",
  };
  const answered = { ...waiting, conversation_id: 5, student: "Omar Fakename", teacher: "", waiting_since: null };
  replies["POST /admin/conversations/find"] = (body: string) => {
    const found = JSON.parse(body).name === "omar" ? [answered] : JSON.parse(body).name ? [] : [waiting, answered];
    return { total: 2, waiting: 1, conversations: found, more: found.length > 1 };
  };
  replies["POST /admin/conversations/5/open"] = {
    student: "Omar Fakename", grade: "5", section: "B", subject: "Math", teacher: "", can_write: false, older_hidden: false,
    messages: [
      { message_id: 1, from_teacher: false, mine: false, sender: "Google Parent", text: "Private words", sent_at: "2027-03-01T09:00:00Z" },
      { message_id: 2, from_teacher: true, mine: false, sender: null, text: "Private answer", sent_at: "2027-03-01T12:00:00Z" },
    ],
  };
  render(<App />);
  await screen.findByText(translate("ar", "adminMessageTotal", { total: "2", waiting: "1" }));
  const line = (item: StoredConversation) => translate("ar", "adminConversation", {
    name: item.student, grade: "5", section: "B", subject: "Math", teacher: item.teacher || "-", count: "3" });
  screen.getByText(line(waiting));
  screen.getByText(translate("ar", "adminWaiting", { time: formatTime("ar", waiting.waiting_since!) }));
  screen.getByText(translate("ar", "adminAnswered", { time: formatTime("ar", answered.last_at) }));
  screen.getByText(ar.adminMoreMessages);

  const input = screen.getByLabelText(ar.adminMessageFind);
  const search = async (name: string) => {
    await waitFor(() => expect(screen.getByRole("main").getAttribute("aria-busy")).toBe("false"));
    fireEvent.change(input, { target: { value: name } });
    fireEvent.submit(input.closest("form")!);
  };
  await search("nobody");
  await screen.findByText(ar.adminNotFound);
  await search("omar");
  await screen.findByText(line(answered));
  await waitFor(() => expect(screen.queryByText(line(waiting))).toBeNull());

  await waitFor(() => expect(screen.getByRole("main").getAttribute("aria-busy")).toBe("false"));
  const open = screen.getByRole("button", { name: ar.adminOpenConversation, hidden: true });
  vi.mocked(window.confirm).mockReturnValue(false);
  fireEvent.click(open);
  expect(called("POST /admin/conversations/5/open")).toBeUndefined();
  vi.mocked(window.confirm).mockReturnValue(true);
  fireEvent.click(open);
  await screen.findByText("Private words");
  expect(window.confirm).toHaveBeenLastCalledWith(ar.adminConfirmOpen);
  screen.getByText(`${ar.sideFamily}: Google Parent`);
  screen.getByText(ar.sideTeacher);
  fireEvent.click(screen.getByRole("button", { name: ar.adminClose, hidden: true }));
  expect(screen.queryByText("Private words")).toBeNull();
});

test("removals and a new link need confirmation, and a locked family can be unlocked", async () => {
  replies["GET /admin/families"] = [{ ...FAMILY, locked: true }];
  replies["POST /admin/families/7/link"] = { family_id: 7, link: "http://localhost:8000/#invite=second" };
  vi.mocked(window.confirm).mockReturnValue(false);
  render(<App />);
  const removeChild = await screen.findByRole("button", { name: `${ar.adminRemove}: Maya Sami Omar Fakename`, hidden: true });
  const removeMember = screen.getByRole("button", { name: `${ar.adminRemove}: p***@example.test`, hidden: true });
  const replace = screen.getByRole("button", { name: ar.adminReplace, hidden: true });
  for (const item of [removeChild, removeMember, replace]) fireEvent.click(item);
  expect(calls.some((call) => call.key.startsWith("POST /admin/families"))).toBe(false);

  vi.mocked(window.confirm).mockReturnValue(true);
  for (const [item, key] of [
    [removeChild, "POST /admin/families/7/children/11/remove"],
    [removeMember, "POST /admin/families/7/members/3/remove"], [replace, "POST /admin/families/7/link"],
    [button(ar.adminUnlock), "POST /admin/families/7/unlock"],
  ] as const) {
    fireEvent.click(item);
    await waitFor(() => expect(called(key)).toBeTruthy());
    await waitFor(() => expect(screen.getByRole("main").getAttribute("aria-busy")).toBe("false"));
  }
  screen.getByDisplayValue("http://localhost:8000/#invite=second");
});

test("links a student who shares a name, and explains a refusal", async () => {
  replies["POST /admin/students/find"] = [
    { student_id: 21, name: "Shared Name", grade: "5", section: "A", family_id: 4 },
    { student_id: 22, name: "Shared Name", grade: "5", section: "B", family_id: null },
  ];
  replies["POST /admin/families/7/children"] = refused("student_taken");
  render(<App />);
  const input = await screen.findByLabelText(ar.adminAddChild);
  fireEvent.change(input, { target: { value: "Shared Name Of Two" } });
  fireEvent.submit(input.closest("form")!);
  const name = translate("ar", "adminLinkStudent", { name: "Shared Name", grade: "5", section: "B" });
  fireEvent.click(await screen.findByRole("button", { name, hidden: true }));
  screen.getByText(translate("ar", "adminInFamily", { name: "Shared Name", grade: "5", section: "A", id: "4" }));
  await screen.findByText(ar.error_student_taken);
  expect(JSON.parse(called("POST /admin/families/7/children")!.body as string)).toEqual({ student_id: 22 });
});

test("search finds a family by child, and locked families come first", async () => {
  replies["GET /admin/families"] = [
    { ...FAMILY, family_id: 1, locked: true, children: [] }, FAMILY, { ...FAMILY, family_id: 9, label: "Other", children: [] },
  ];
  render(<App />);
  await screen.findByRole("heading", { name: ar.adminFamilies });
  const headings = () => screen.getAllByRole("article").map((item) => within(item).getByRole("heading", { level: 3 }).textContent);
  expect(headings()[0]).toContain(translate("ar", "adminFamily", { id: "1" }));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "maya" } });
  expect(headings()).toHaveLength(1);
  expect(headings()[0]).toContain(translate("ar", "adminFamily", { id: "7" }));
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "nobody" } });
  replies["POST /admin/students/find"] = [];
  await screen.findByText(ar.adminNoMatch);
});

test("the main search also shows students, linked or not, and explains a failure", async () => {
  const student = { student_id: 21, name: "Omar Fakename", grade: "7", section: "A", family_id: null };
  replies["POST /admin/students/find"] = [student, { ...student, student_id: 22, name: "Omar Otherfake", family_id: 4 }];
  render(<App />);
  const search = await screen.findByRole("searchbox");
  for (const value of ["o", "om", "omar"]) fireEvent.change(search, { target: { value } });
  screen.getByText(ar.adminSearching);
  await screen.findByText(translate("ar", "adminUnlinked", { name: "Omar Fakename", grade: "7", section: "A" }));
  screen.getByText(translate("ar", "adminInFamily", { name: "Omar Otherfake", grade: "7", section: "A", id: "4" }));
  expect(screen.queryByText(ar.adminNoMatch)).toBeNull();
  const sent = calls.filter((call) => call.key === "POST /admin/students/find");
  expect(sent.map((call) => JSON.parse(call.body as string))).toEqual([{ name: "omar" }]);

  replies["POST /admin/students/find"] = refused("no_term");
  fireEvent.change(search, { target: { value: "omar f" } });
  expect(screen.queryByText(ar.adminLinkHint)).toBeNull();
  await screen.findByText(ar.error_no_term);
  replies["POST /admin/students/find"] = new Response("{}", { status: 401 });
  fireEvent.change(search, { target: { value: "omar fa" } });
  await waitFor(() => expect(screen.queryByRole("searchbox")).toBeNull());
});

test("search ignores spelling variants, word order, and the kind of digits", () => {
  // Invented Arabic names, written as code points because repository files are in English.
  const alef = "\u0627", hamza = "\u0623", rest = "\u062d\u0645\u062f";
  const family = { ...FAMILY, label: "Bus 12", children: [{ ...FAMILY.children[0]!, name: `${hamza}${rest} Sami Fakename` }] };
  const heading = translate("ar", "adminFamily", { id: "7" });
  for (const text of ["", " ", `${alef}${rest}`, `fakename ${alef}${rest}`, "7", "\u0667", heading, "bus", "12"]) {
    expect(matchesFamily(family, heading, text), text).toBe(true);
  }
  for (const text of ["70", "8", "bus nobody"]) expect(matchesFamily(family, heading, text), text).toBe(false);
});

test("an account is found by its full email and deleted after confirmation", async () => {
  replies["POST /admin/accounts/find"] = [
    { user_id: 3, role: "parent", status: "active", last_sign_in_at: "2027-03-01T09:00:00Z", family_ids: [7] }];
  vi.mocked(window.confirm).mockReturnValue(false);
  render(<App />);
  const input = await screen.findByLabelText(ar.adminEmail);
  fireEvent.change(input, { target: { value: "parent@example.test" } });
  fireEvent.submit(input.closest("form")!);
  const remove = await screen.findByRole("button", { name: ar.adminDeleteAccount });
  expect(JSON.parse(called("POST /admin/accounts/find")!.body as string)).toEqual({ email: "parent@example.test" });
  fireEvent.click(remove);
  expect(called("POST /admin/accounts/3/delete")).toBeUndefined();
  vi.mocked(window.confirm).mockReturnValue(true);
  fireEvent.click(remove);
  await screen.findByText(ar.adminAccountDeleted);
  expect(called("POST /admin/accounts/3/delete")).toBeTruthy();
  expect(screen.queryByRole("button", { name: ar.adminDeleteAccount })).toBeNull();
});

test("without a term only the term form is shown", async () => {
  replies["GET /admin/term"] = null;
  replies["GET /admin/families"] = [];
  render(<App />);
  await screen.findByText(ar.adminNoTerm);
  for (const name of [ar.adminHolidays, ar.adminFamilies]) expect(screen.queryByRole("heading", { name })).toBeNull();
  for (const [label, value] of [[ar.adminTermName, "New"], [ar.adminStart, "2027-01-31"], [ar.adminEnd, "2027-01-01"]] as const) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  replies["POST /admin/term"] = refused("term_dates");
  fireEvent.click(button(ar.adminSaveTerm));
  await screen.findByText(ar.error_term_dates);
});
