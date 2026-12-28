import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import {
  adminApi, type Account, type ClassInfo, type Family, type Father, type FoundConversations, type FoundStudent,
  type LastRead, type NewLink, type RowProblem, type Term,
} from "./adminApi";
import { MessagePanel, TeacherStatus } from "./AdminMessages";
import { ApiError } from "./api";
import { codeKey, formatDate, formatTime, type Language, type TextKey } from "./i18n";
import { normalize } from "./understand";

export type Translate = (key: TextKey, values?: Record<string, string>) => string;
/** Runs one change and returns undefined when it failed. The page shows the result, or `failed` receives the reason. */
export type Run = <T>(
  work: () => Promise<T>, done?: TextKey | null, failed?: (reason: TextKey) => void,
) => Promise<T | undefined>;

interface Props { language: Language; t: Translate; onSessionEnded: () => void }

/** One entry per kind of problem, because a wrong column repeats the same problem in every row. */
function groupProblems(problems: RowProblem[]) {
  const groups = new Map<string, number[]>();
  for (const { row, codes } of problems) {
    for (const code of codes) groups.set(code, [...(groups.get(code) ?? []), row]);
  }
  return groups;
}

/** Shorten sorted row numbers, such as 2-4, 9. The marks keep the order right in Arabic text. */
export function rowRanges(rows: number[]) {
  const ranges: [number, number][] = [];
  for (const row of rows) {
    const last = ranges.at(-1);
    if (last && row === last[1] + 1) last[1] = row;
    else ranges.push([row, row]);
  }
  return ranges.map(([from, to]) => (from === to ? `${from}` : `\u2066${from}-${to}\u2069`)).join(", ");
}

/** The server returns at most this many students for one search. */
const MAX_FOUND_STUDENTS = 20;
/** Wait for a pause in typing before asking the server. */
const SEARCH_DELAY = 300;

/** Every typed word must appear in the family's number, label, or children, in any order. */
export function matchesFamily(family: Family, heading: string, search: string) {
  const text = [heading, family.label ?? "", ...family.children.map((child) => child.name)]
    .map((item) => normalize(item).replace(/\s+/g, "")).join(" ");
  return normalize(search).split(/\s+/).filter(Boolean).every((word) =>
    // A short number means the family's number, so 1 does not also find 10.
    /^\d+$/.test(word) ? String(family.family_id) === word || normalize(family.label ?? "").includes(word) : text.includes(word));
}

export function Admin({ language, t, onSessionEnded }: Props) {
  const [term, setTerm] = useState<Term | null>();
  const [families, setFamilies] = useState<Family[]>([]);
  const [classes, setClasses] = useState<ClassInfo[]>([]);
  const [lastRead, setLastRead] = useState<LastRead | null>(null);
  const [talks, setTalks] = useState<FoundConversations>({ total: 0, waiting: 0, conversations: [], more: false });
  const [message, setMessage] = useState<{ key: TextKey; failed: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const sessionEnded = useRef(onSessionEnded);
  sessionEnded.current = onSessionEnded;

  const refresh = useCallback(async () => {
    const [newTerm, newFamilies, newClasses, newLastRead, newTalks] = await Promise.all([
      adminApi.term(), adminApi.families(), adminApi.classes(), adminApi.lastRead(), adminApi.findConversations(""),
    ]);
    setTerm(newTerm);
    setFamilies(newFamilies);
    setClasses(newClasses);
    setLastRead(newLastRead);
    setTalks(newTalks);
  }, []);

  const load = useCallback(async () => {
    setLoadFailed(false);
    try {
      await refresh();
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) sessionEnded.current();
      else setLoadFailed(true);
    }
  }, [refresh]);

  useEffect(() => { void load(); }, [load]);

  const run: Run = async (work, done = "adminDone", failed) => {
    if (busy) return undefined;
    setBusy(true);
    setMessage(null);
    try {
      const result = await work();
      await refresh();
      if (done) setMessage({ key: done, failed: false });
      return result;
    } catch (reason) {
      const error = reason instanceof ApiError ? reason : undefined;
      const key = codeKey("error", error?.code, "adminFailed");
      if (error?.status === 401) sessionEnded.current();
      else if (failed) failed(key);
      else setMessage({ key, failed: true });
      return undefined;
    } finally {
      setBusy(false);
    }
  };

  if (loadFailed) {
    return (
      <main className="welcome" role="alert">
        <p>{t("connectionError")}</p>
        <button className="primary" onClick={() => void load()}>{t("retry")}</button>
      </main>
    );
  }
  if (term === undefined) return <main className="welcome"><p role="status">{t("loading")}</p></main>;
  return (
    <main className="admin" aria-busy={busy}>
      <div className="admin-message" role="status">
        {message && <p className={message.failed ? "notice" : "notice good"}>{t(message.key)}</p>}
      </div>
      <TermPanel term={term} language={language} t={t} run={run} />
      {term && <HolidayPanel term={term} language={language} t={t} run={run} />}
      {term && <StudentPanel term={term} t={t} run={run} />}
      {term && <FamilyPanel families={families} t={t} run={run} sessionEnded={sessionEnded} />}
      {term && <ClassPanel classes={classes} lastRead={lastRead} language={language} t={t} run={run} />}
      {term && <MessagePanel latest={talks} language={language} t={t} run={run} />}
      <AccountPanel language={language} t={t} run={run} />
    </main>
  );
}

function TermPanel({ term, language, t, run }: { term: Term | null; language: Language; t: Translate; run: Run }) {
  const [name, setName] = useState(term?.name ?? "");
  const [start, setStart] = useState(term?.starts_on ?? "");
  const [end, setEnd] = useState(term?.ends_on ?? "");

  function save(event: FormEvent) {
    event.preventDefault();
    void run(() => adminApi.setTerm({ name, starts_on: start, ends_on: end }));
  }

  return (
    <section>
      <h2>{t("adminTerm")}</h2>
      <p>
        {term
          ? t("adminTermDates", {
            name: term.name, start: formatDate(language, term.starts_on, true), end: formatDate(language, term.ends_on, true),
          })
          : t("adminNoTerm")}
      </p>
      <details open={!term}>
        <summary>{t("adminManage")}</summary>
        <form className="fields" onSubmit={save}>
          <label>{t("adminTermName")}
            <input required maxLength={50} value={name} onChange={(event) => setName(event.target.value)} />
          </label>
          <label>{t("adminStart")}
            <input required type="date" value={start} onChange={(event) => setStart(event.target.value)} />
          </label>
          <label>{t("adminEnd")}
            <input required type="date" value={end} onChange={(event) => setEnd(event.target.value)} />
          </label>
          <button className="primary">{t("adminSaveTerm")}</button>
          <small>{t("adminNewTermHint")}</small>
        </form>
      </details>
    </section>
  );
}

function HolidayPanel({ term, language, t, run }: { term: Term; language: Language; t: Translate; run: Run }) {
  const [name, setName] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");

  function chooseStart(day: string) {
    setStart(day);
    if (end < day) setEnd(day); // Many holidays last one day. An empty end counts as earlier.
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!await run(() => adminApi.addHoliday({ name, starts_on: start, ends_on: end }))) return;
    setName("");
    setStart("");
    setEnd("");
  }

  return (
    <section>
      <h2>{t("adminHolidays")}</h2>
      {term.holidays.length === 0 && <p>{t("adminNoHolidays")}</p>}
      {term.holidays.length > 0 && (
        <ul className="rows">
          {term.holidays.map(({ holiday_id: id, name: holiday, starts_on: first, ends_on: last }) => (
            <li key={id}>
              <span>
                {first === last
                  ? t("adminHolidayDay", { name: holiday, date: formatDate(language, first) })
                  : t("adminTermDates", {
                    name: holiday, start: formatDate(language, first), end: formatDate(language, last),
                  })}
              </span>
              <button aria-label={`${t("adminRemove")}: ${holiday}`} onClick={() => {
                if (window.confirm(t("adminConfirmHoliday"))) void run(() => adminApi.removeHoliday(id));
              }}>{t("adminRemove")}</button>
            </li>
          ))}
        </ul>
      )}
      <form className="fields" onSubmit={(event) => void add(event)}>
        <label>{t("adminHolidayName")}
          <input required maxLength={50} value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label>{t("adminHolidayFrom")}
          <input required type="date" min={term.starts_on} max={term.ends_on} value={start}
            onChange={(event) => chooseStart(event.target.value)} />
        </label>
        <label>{t("adminHolidayTo")}
          <input required type="date" min={start || term.starts_on} max={term.ends_on} value={end}
            onChange={(event) => setEnd(event.target.value)} />
        </label>
        <button className="primary">{t("adminAddHoliday")}</button>
        <small>{t("adminHolidayHint")}</small>
      </form>
    </section>
  );
}

function StudentPanel({ term, t, run }: { term: Term; t: Translate; run: Run }) {
  const total = term.sections.reduce((sum, item) => sum + item.students, 0);
  const sections = (items: Term["sections"]) => (
    <ul className="sections">
      {items.map((item) => (
        <li key={`${item.grade}-${item.section}`}>
          {t("adminSection", { grade: item.grade, section: item.section, count: String(item.students) })}
        </li>
      ))}
    </ul>
  );

  return (
    <section>
      <h2>{t("adminStudents")}</h2>
      <p>{total ? t("adminStudentTotal", { count: String(total) }) : t("adminNoStudents")}</p>
      {sections(term.sections)}
      <Upload
        texts={{
          file: "adminFile", hint: "adminFileHint", check: "adminCheck", changes: "adminChanges",
          save: "adminImport", saved: "adminImported",
        }}
        check={adminApi.checkList} save={adminApi.importList} t={t} run={run}
        notes={({ shared_names }, { removed_from_families }) => (
          <>
            {removed_from_families > 0 && (
              <p className="warning">{t("adminRemovedFamilies", { count: String(removed_from_families) })}</p>
            )}
            {shared_names > 0 && <p>{t("adminShared", { count: String(shared_names) })}</p>}
          </>
        )}
        details={(checked) => sections(checked.sections)}
      />
    </section>
  );
}

interface CheckedFile<Changes> { problems: RowProblem[]; changes: Changes | null }

interface UploadProps<Changes extends object, Checked extends CheckedFile<Changes>> {
  texts: Record<"file" | "hint" | "check" | "changes" | "save" | "saved", TextKey>;
  check: (file: Blob) => Promise<Checked>;
  save: (file: Blob, expected: Changes) => Promise<unknown>;
  /** What to read before saving, and what may follow the buttons because it can be long. */
  notes?: (checked: Checked, changes: Changes) => ReactNode;
  details?: (checked: Checked) => ReactNode;
  t: Translate;
  run: Run;
}

/** Choose an Excel file, check it, then save it. The save button is always shown, so the order is clear. */
function Upload<Changes extends object, Checked extends CheckedFile<Changes>>(
  { texts, check, save, notes, details, t, run }: UploadProps<Changes, Checked>,
) {
  const [file, setFile] = useState<File | null>(null);
  const [checked, setChecked] = useState<Checked | null>(null);
  const [failure, setFailure] = useState<TextKey | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const changes = checked?.changes;
  const problem = checked?.problems.length ? "adminProblems" : failure;

  function choose(next: File | null) {
    setFile(next);
    setChecked(null);
    setFailure(null);
    if (!next && input.current) input.current.value = "";
  }

  async function checkFile(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setChecked(null);
    setFailure(null);
    const result = await run(() => check(file), null, setFailure);
    if (result) setChecked(result);
  }

  async function saveFile() {
    if (!file || !changes) return;
    if (await run(() => save(file, changes), texts.saved, setFailure)) choose(null);
    else setChecked(null);
  }

  return (
    <>
      <form className="fields" onSubmit={(event) => void checkFile(event)}>
        <label>{t(texts.file)}
          <input ref={input} type="file" accept=".xlsx" onChange={(event) => choose(event.target.files?.[0] ?? null)} />
        </label>
        <button className="primary" disabled={!file}>{t(texts.check)}</button>
        <small>{t(texts.hint)}</small>
      </form>
      <div className="result">
        {checked && changes && (
          <>
            <p>{t(texts.changes, Object.fromEntries(
              Object.entries(changes).map(([key, value]) => [key, String(value)]),
            ))}</p>
            {notes?.(checked, changes)}
          </>
        )}
        <div className="buttons">
          <button className="primary" disabled={!changes} onClick={() => void saveFile()}>{t(texts.save)}</button>
          {changes && <button onClick={() => choose(null)}>{t("adminCancel")}</button>}
          {!changes && !problem && <small>{t("adminCheckFirst")}</small>}
        </div>
        {problem && <p className="notice" role="alert">{t(problem)}</p>}
        {checked && (changes ? details?.(checked) : <RowProblems problems={checked.problems} t={t} />)}
      </div>
    </>
  );
}

function RowProblems({ problems, t }: { problems: RowProblem[]; t: Translate }) {
  return (
    <ul>
      {[...groupProblems(problems)].map(([code, rows]) => (
        <li key={code}>
          {t("adminRow", {
            text: t(codeKey("row", code, "adminProblems")), count: String(rows.length), rows: rowRanges(rows),
          })}
        </li>
      ))}
    </ul>
  );
}

/** One line per section, with a text for each of its classes. */
function SectionList({ classes, text, t }: { classes: ClassInfo[]; text: (item: ClassInfo) => string; t: Translate }) {
  const sections = new Map<string, ClassInfo[]>();
  for (const item of classes) {
    const key = `${item.grade}-${item.section}`;
    sections.set(key, [...(sections.get(key) ?? []), item]);
  }
  return (
    <ul className="rows">
      {[...sections.values()].map((items) => (
        <li key={items[0]!.class_id}>
          {t("adminClassSection", {
            grade: items[0]!.grade, section: items[0]!.section, subjects: items.map(text).join(t("listSeparator")),
          })}
        </li>
      ))}
    </ul>
  );
}

/** How current the posts are that families get their answers from. */
function ReadStatus({ classes, lastRead, language, t }: {
  classes: ClassInfo[]; lastRead: LastRead | null; language: Language; t: Translate;
}) {
  if (!lastRead) return <p>{t("adminNeverRead")}</p>;
  const outdated = classes.filter((item) => item.outdated);
  const time = formatTime(language, lastRead.finished_at);
  return (
    <>
      <p>{t(lastRead.status === "failed" ? "adminReadFailed" : "adminLastRead", { time })}</p>
      {lastRead.failed_accounts.length > 0 && (
        <p className="warning">{t("adminReadAccounts", { numbers: lastRead.failed_accounts.join(", ") })}</p>
      )}
      {outdated.length > 0 && (
        <details>
          <summary className="warning">{t("adminOutdated", { count: String(outdated.length) })}</summary>
          <SectionList classes={outdated} text={(item) => item.subject} t={t} />
        </details>
      )}
      {lastRead.unlinked_courses > 0 && (
        <p>{t("adminUnlinkedCourses", { count: String(lastRead.unlinked_courses) })}</p>
      )}
    </>
  );
}

function ClassPanel({ classes, lastRead, language, t, run }: {
  classes: ClassInfo[]; lastRead: LastRead | null; language: Language; t: Translate; run: Run;
}) {
  const skipped = classes.filter((item) => item.skipped_families.length > 0);

  return (
    <section>
      <h2>{t("adminClasses")}</h2>
      <p>{classes.length ? t("adminClassTotal", { count: String(classes.length) }) : t("adminNoClasses")}</p>
      {classes.length > 0 && <ReadStatus classes={classes} lastRead={lastRead} language={language} t={t} />}
      {classes.length > 0 && <TeacherStatus classes={classes} t={t} />}
      {skipped.length > 0 && (
        <div className="result">
          <p className="warning">{t("adminSkipped")}</p>
          <ul>
            {skipped.map((item) => (
              <li key={item.class_id}>
                {t("adminSkippedClass", {
                  subject: item.subject, grade: item.grade, section: item.section, ids: item.skipped_families.join(", "),
                })}
              </li>
            ))}
          </ul>
        </div>
      )}
      {classes.length > 0 && (
        <details>
          <summary>{t("adminShowClasses")}</summary>
          <SectionList classes={classes} text={(item) => `${item.subject} (${item.joined})`} t={t} />
        </details>
      )}
      <Upload
        texts={{
          file: "adminClassFile", hint: "adminClassHint", check: "adminCheckClasses", changes: "adminClassChanges",
          save: "adminSaveClasses", saved: "adminClassesSaved",
        }}
        check={adminApi.checkClasses} save={adminApi.importClasses} t={t} run={run}
        notes={({ without_teacher: count }) => (
          count === null
            ? <p>{t("adminFileNoTeachers")}</p>
            : count > 0 && <p>{t("adminFileWithoutTeacher", { count: String(count) })}</p>
        )}
      />
    </section>
  );
}

/** Find siblings by their father's name, confirm them, and create their family link in one step. */
function FatherSearch({ t, run, onLink }: { t: Translate; run: Run; onLink: (link: NewLink | undefined) => void }) {
  const [name, setName] = useState("");
  const [found, setFound] = useState<Father[] | null>(null);
  const [left, setLeft] = useState<Set<number>>(new Set()); // Students the administrator unchecked.

  async function find(event: FormEvent) {
    event.preventDefault();
    setFound(null);
    setLeft(new Set());
    const result = await run(() => adminApi.findFathers(name), null);
    if (result) setFound(result);
  }

  function toggle(id: number) {
    const next = new Set(left);
    if (!next.delete(id)) next.add(id);
    setLeft(next);
  }

  async function create(father: string, students: number[]) {
    const link = await run(() => adminApi.createFamily(students.length, father.slice(0, 100), students), null);
    if (!link) return;
    setFound(null);
    setName("");
    onLink(link);
  }

  return (
    <>
      <form className="fields" onSubmit={(event) => void find(event)}>
        <label>{t("adminFather")}
          <input required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <button className="primary">{t("adminFindFather")}</button>
        <small>{t("adminFatherHint")}</small>
      </form>
      {found?.length === 0 && <p>{t("adminNoFather")}</p>}
      {found?.map((item) => {
        const chosen = item.children
          .filter((child) => child.family_id === null && !left.has(child.student_id)).map((child) => child.student_id);
        return (
          <div className="result" key={item.children[0]!.student_id} role="group" aria-label={item.father}>
            <h3 dir="auto">{t("adminFatherOf", { father: item.father })}</h3>
            {item.similar && <small>{t("adminSimilar")}</small>}
            <ul className="rows">
              {item.children.map(({ student_id, name: full, grade, section, family_id }) => (
                <li key={student_id}>
                  {family_id === null
                    ? (
                      <label className="check">
                        <input type="checkbox" checked={!left.has(student_id)} onChange={() => toggle(student_id)} />
                        <span dir="auto">{t("adminChild", { name: full, grade, section })}</span>
                      </label>
                    )
                    : t("adminInFamily", { name: full, grade, section, id: String(family_id) })}
                </li>
              ))}
            </ul>
            {item.children.some((child) => child.family_id === null) && (
              <button className="primary" disabled={!chosen.length} onClick={() => void create(item.father, chosen)}>
                {t("adminCreateSiblings", { count: String(chosen.length) })}
              </button>
            )}
          </div>
        );
      })}
      {found && found.length >= MAX_FOUND_STUDENTS && <p>{t("adminManyFound")}</p>}
    </>
  );
}

function FamilyPanel({ families, t, run, sessionEnded }: {
  families: Family[]; t: Translate; run: Run; sessionEnded: RefObject<() => void>;
}) {
  const [label, setLabel] = useState("");
  const [seats, setSeats] = useState("1");
  const [search, setSearch] = useState("");
  const [students, setStudents] = useState<FoundStudent[] | null>(null);
  const [searchError, setSearchError] = useState<TextKey | null>(null);
  const [link, setLink] = useState<NewLink | null>(null);
  const [copied, setCopied] = useState(false);
  const [carried, setCarried] = useState<{ families: number; children: number; families_to_review: number[] } | null>(null);
  const linkBox = useRef<HTMLDivElement>(null);

  useEffect(() => { if (link) linkBox.current?.scrollIntoView?.({ block: "center" }); }, [link]);

  // Search again when the families change, because a student may have been linked or removed.
  const query = search.trim();
  useEffect(() => {
    if (query.length < 2) return;
    let current = true; // A slow reply must not replace the result of a newer search.
    const timer = setTimeout(async () => {
      try {
        const result = await adminApi.findStudents(query);
        if (current) { setStudents(result); setSearchError(null); }
      } catch (reason) {
        if (!current) return;
        const error = reason instanceof ApiError ? reason : undefined;
        if (error?.status === 401) sessionEnded.current();
        else { setStudents(null); setSearchError(codeKey("error", error?.code, "connectionError")); }
      }
    }, SEARCH_DELAY);
    return () => { current = false; clearTimeout(timer); };
  }, [query, families, sessionEnded]);

  function changeSearch(text: string) {
    setSearch(text);
    setStudents(null);
    setSearchError(null);
  }

  function show(next: NewLink | undefined) {
    if (!next) return;
    setLink(next);
    setCopied(false);
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    const created = await run(() => adminApi.createFamily(Number(seats), label.trim()), null);
    if (created) setLabel("");
    show(created);
  }

  async function copy() {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link.link);
      setCopied(true);
    } catch {
      linkBox.current?.querySelector("input")?.select(); // Copying is blocked, so leave it selected.
    }
  }

  const shown = families
    .filter((family) => matchesFamily(family, t("adminFamily", { id: String(family.family_id) }), search))
    .sort((a, b) => Number(b.locked) - Number(a.locked) || b.family_id - a.family_id);

  return (
    <section>
      <h2>{t("adminFamilies")}</h2>
      <FatherSearch t={t} run={run} onLink={show} />
      <details>
        <summary>{t("adminEmptyFamily")}</summary>
        <form className="fields" onSubmit={(event) => void create(event)}>
          <label>{t("adminLabel")}
            <input maxLength={100} value={label} onChange={(event) => setLabel(event.target.value)} />
          </label>
          <label>{t("adminSeats")}
            <input required type="number" min={1} max={20} value={seats} onChange={(event) => setSeats(event.target.value)} />
          </label>
          <button className="primary">{t("adminCreate")}</button>
        </form>
      </details>
      {link && (
        <div className="result" ref={linkBox}>
          <p>{t("adminLinkOnce", { id: String(link.family_id) })}</p>
          <div className="buttons">
            <input readOnly dir="ltr" value={link.link} aria-label={t("adminLinkOnce", { id: String(link.family_id) })}
              onFocus={(event) => event.target.select()} />
            <button className="primary" onClick={() => void copy()}>{t(copied ? "adminCopied" : "adminCopy")}</button>
          </div>
        </div>
      )}
      {families.some((family) => !family.in_current_term) && (
        <div className="result">
          <p>{t("adminCarryHint")}</p>
          <button onClick={() => void run(adminApi.carryOver).then((result) => result && setCarried(result))}>
            {t("adminCarry")}
          </button>
        </div>
      )}
      {carried && (
        <p>
          {t("adminCarried", { families: String(carried.families), children: String(carried.children) })}{" "}
          {carried.families_to_review.length > 0 && t("adminReview", { ids: carried.families_to_review.join(", ") })}
        </p>
      )}
      <input className="search" type="search" maxLength={200} value={search} aria-label={t("adminSearch")}
        placeholder={t("adminSearch")} onChange={(event) => changeSearch(event.target.value)} />
      <div role="status">
        {!query && families.length === 0 && <p>{t("adminNoFamilies")}</p>}
        {searchError && <p className="notice">{t(searchError)}</p>}
        {query.length > 1 && !students && !searchError && <p>{t("adminSearching")}</p>}
        {query && shown.length === 0 && (students?.length === 0 || query.length < 2) && <p>{t("adminNoMatch")}</p>}
        {students && students.length > 0 && (
          <div className="result">
            <ul className="rows">
              {students.map(({ student_id, name, grade, section, family_id }) => (
                <li key={student_id}>
                  {family_id === null
                    ? t("adminUnlinked", { name, grade, section })
                    : t("adminInFamily", { name, grade, section, id: String(family_id) })}
                </li>
              ))}
            </ul>
            {students.length === MAX_FOUND_STUDENTS && <p>{t("adminManyFound")}</p>}
            {students.some((student) => student.family_id === null) && <small>{t("adminLinkHint")}</small>}
          </div>
        )}
      </div>
      {shown.map((family) => <FamilyCard key={family.family_id} family={family} t={t} run={run} onLink={show} />)}
    </section>
  );
}

function FamilyCard({ family, t, run, onLink }: {
  family: Family; t: Translate; run: Run; onLink: (link: NewLink | undefined) => void;
}) {
  const [seats, setSeats] = useState(String(family.seats));
  const [name, setName] = useState("");
  const [found, setFound] = useState<FoundStudent[] | null>(null);
  const id = family.family_id;

  async function find(event: FormEvent) {
    event.preventDefault();
    setFound(null);
    const result = await run(() => adminApi.findStudents(name), null);
    if (result) setFound(result);
  }

  async function add(student: number) {
    if ((await run(() => adminApi.addChild(id, student))) === undefined) return;
    setFound(null);
    setName("");
  }

  return (
    <article className="family">
      <h3>
        {t("adminFamily", { id: String(id) })} {family.label && <span dir="auto">· {family.label}</span>}
        {family.locked && <span className="tag bad">{t("adminLocked")}</span>}
        {!family.in_current_term && <span className="tag">{t("adminEarlier")}</span>}
      </h3>
      <p>{t("adminCounts", {
        children: String(family.children.length), seats: String(family.seats),
        members: String(family.members.length), limit: String(family.account_limit),
      })}</p>
      {family.locked && (
        <button className="primary" onClick={() => void run(() => adminApi.unlock(id))}>{t("adminUnlock")}</button>
      )}
      <details>
        <summary>{t("adminManage")}</summary>
        <h4>{t("adminChildren")}</h4>
        {family.children.length === 0 && <p>{t("adminNone")}</p>}
        <ul className="rows">
          {family.children.map((child) => (
            <li key={child.student_id}>
              <span dir="auto">{t("adminChild", { name: child.name, grade: child.grade, section: child.section })}</span>
              <button aria-label={`${t("adminRemove")}: ${child.name}`} onClick={() => {
                if (window.confirm(t("adminConfirmChild"))) void run(() => adminApi.removeChild(id, child.student_id));
              }}>{t("adminRemove")}</button>
            </li>
          ))}
        </ul>
        <h4>{t("adminMembers")}</h4>
        {family.members.length === 0 && <p>{t("adminNone")}</p>}
        <ul className="rows">
          {family.members.map((member) => (
            <li key={member.user_id}>
              <span dir="ltr">{member.email}</span>
              <button aria-label={`${t("adminRemove")}: ${member.email}`} onClick={() => {
                if (window.confirm(t("adminConfirmMember"))) void run(() => adminApi.removeMember(id, member.user_id));
              }}>{t("adminRemove")}</button>
            </li>
          ))}
        </ul>
        <form className="fields" onSubmit={(event) => {
          event.preventDefault();
          void run(() => adminApi.setSeats(id, Number(seats)));
        }}>
          <label>{t("adminSeats")}
            <input required type="number" min={1} max={20} value={seats} onChange={(event) => setSeats(event.target.value)} />
          </label>
          <button>{t("adminSaveSeats")}</button>
        </form>
        <form className="fields" onSubmit={(event) => void find(event)}>
          <label>{t("adminAddChild")}
            <input required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />
          </label>
          <button>{t("adminFind")}</button>
        </form>
        {found?.length === 0 && <p>{t("adminNotFound")}</p>}
        <div className="buttons">
          {found?.map((student) => {
            const { name: full, grade, section } = student;
            return student.family_id === null
              ? <button key={student.student_id} onClick={() => void add(student.student_id)}>
                  {t("adminLinkStudent", { name: full, grade, section })}
                </button>
              : <span key={student.student_id}>
                  {t("adminInFamily", { name: full, grade, section, id: String(student.family_id) })}
                </span>;
          })}
        </div>
        {found?.length === MAX_FOUND_STUDENTS && <p>{t("adminManyFound")}</p>}
        <button onClick={() => {
          if (window.confirm(t("adminConfirmReplace"))) void run(() => adminApi.replaceLink(id), null).then(onLink);
        }}>{t("adminReplace")}</button>
      </details>
    </article>
  );
}

function AccountPanel({ language, t, run }: { language: Language; t: Translate; run: Run }) {
  const [email, setEmail] = useState("");
  const [found, setFound] = useState<Account[] | null>(null);

  async function find(event: FormEvent) {
    event.preventDefault();
    setFound(null);
    const result = await run(() => adminApi.findAccounts(email), null);
    if (result) setFound(result);
  }

  async function remove(id: number) {
    if (!window.confirm(t("adminConfirmAccount"))) return;
    if ((await run(() => adminApi.deleteAccount(id), "adminAccountDeleted")) === undefined) return;
    setFound(null);
    setEmail("");
  }

  return (
    <section>
      <h2>{t("adminAccounts")}</h2>
      <form className="fields" onSubmit={(event) => void find(event)}>
        <label>{t("adminEmail")}
          <input required type="email" dir="ltr" maxLength={320} value={email}
            onChange={(event) => { setEmail(event.target.value); setFound(null); }} />
        </label>
        <button>{t("adminFind")}</button>
      </form>
      {found?.length === 0 && <p>{t("adminNoAccount")}</p>}
      <ul className="rows">
        {found?.map((account) => (
          <li key={account.user_id}>
            <span>{t(account.role === "admin" ? "adminAccountAdmin" : "adminAccount", {
              id: String(account.user_id), families: account.family_ids.join(", ") || "-",
              date: account.last_sign_in_at ? formatDate(language, account.last_sign_in_at.slice(0, 10), true) : "-",
            })}</span>
            <button onClick={() => void remove(account.user_id)}>{t("adminDeleteAccount")}</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
