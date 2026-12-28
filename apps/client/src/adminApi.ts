import { request, type Conversation, type HomeworkItem, type Week } from "./api";

export interface SectionCount { grade: string; section: string; students: number }
export interface Period { name: string; starts_on: string; ends_on: string }
export interface Holiday extends Period { holiday_id: number }
export interface Term extends Period { sections: SectionCount[]; holidays: Holiday[] }
export interface Changes {
  added: number; moved: number; unchanged: number; removed: number; removed_from_families: number;
}
export interface RowProblem { row: number; codes: string[]; same_as_row: number | null }
export interface CheckedList {
  problems: RowProblem[]; sections: SectionCount[]; shared_names: number; changes: Changes | null;
}
export interface FamilyChild { student_id: number; name: string; grade: string; section: string }
export interface Family {
  family_id: number; label: string | null; seats: number; account_limit: number; locked: boolean;
  in_current_term: boolean; children: FamilyChild[]; members: { user_id: number; email: string }[];
}
export interface NewLink { family_id: number; link: string }
export interface FoundStudent extends FamilyChild { family_id: number | null }
export interface Father { father: string; similar: boolean; children: FoundStudent[] }
export interface ClassInfo {
  class_id: number; grade: string; section: string; subject: string; joined: number; skipped_families: number[];
  /** Its posts were not read at the latest scheduled time. */
  outdated: boolean;
  /** The teacher as the class links file names them. Both are empty without an email in the file. */
  teacher: string; teacher_email: string;
  /** The teacher has opened the app, so families can write to them. */
  teacher_active: boolean;
}
export interface LastRead {
  finished_at: string; status: "succeeded" | "partial" | "failed"; failed_accounts: number[]; unlinked_courses: number;
}
export interface ClassChanges { added: number; updated: number; unchanged: number; removed: number }
export interface CheckedClasses {
  problems: RowProblem[]; changes: ClassChanges | null;
  /** Null when the file has no teacher emails, which leaves the saved teachers as they are. */
  without_teacher: number | null;
}
/** What the archive can show. The newest week comes first. */
export interface ArchiveChoices { sections: { section_id: number; grade: string; section: string }[]; weeks: Week[] }
export interface ArchivedWeek {
  week: Week;
  lessons: HomeworkItem[]; homework: HomeworkItem[]; exams: HomeworkItem[]; announcements: HomeworkItem[];
  /** Subjects that were not read after the week, so some of their posts may be missing. */
  unverified_subjects: string[];
}
export interface StoredConversation {
  conversation_id: number; student: string; grade: string; section: string; subject: string; teacher: string;
  messages: number; last_at: string;
  /** The first message that the teacher has not answered yet. */
  waiting_since: string | null;
}
export interface FoundConversations {
  total: number; waiting: number; conversations: StoredConversation[]; more: boolean;
}
export interface Account {
  user_id: number; role: string; status: string; last_sign_in_at: string | null; family_ids: number[];
}
export interface CarryOver { families: number; children: number; families_to_review: number[] }

const query = (counts: object) =>
  new URLSearchParams(Object.entries(counts).map(([key, value]) => [key, String(value)]));
const family = (id: number) => `/admin/families/${id}`;

export const adminApi = {
  term: () => request<Term | null>("/admin/term"),
  setTerm: (body: Period) => request<Term>("/admin/term", "POST", body),
  addHoliday: (body: Period) => request<unknown>("/admin/holidays", "POST", body),
  removeHoliday: (id: number) => request<unknown>(`/admin/holidays/${id}/remove`, "POST"),
  checkList: (file: Blob) => request<CheckedList>("/admin/students/check", "POST", file),
  importList: (file: Blob, expected: Changes) =>
    request<Term>(`/admin/students/import?${query(expected)}`, "POST", file),
  classes: () => request<ClassInfo[]>("/admin/classes"),
  lastRead: () => request<LastRead | null>("/admin/last-read"),
  archive: () => request<ArchiveChoices>("/admin/archive"),
  archivedWeek: (section: number, first: string) => request<ArchivedWeek>(`/admin/archive/${section}/${first}`),
  checkClasses: (file: Blob) => request<CheckedClasses>("/admin/classes/check", "POST", file),
  importClasses: (file: Blob, expected: ClassChanges) =>
    request<unknown>(`/admin/classes/import?${query(expected)}`, "POST", file),
  findConversations: (name: string) =>
    request<FoundConversations>("/admin/conversations/find", "POST", { name }),
  openConversation: (id: number) => request<Conversation>(`/admin/conversations/${id}/open`, "POST"),
  findFathers: (name: string) => request<Father[]>("/admin/fathers/find", "POST", { name }),
  findStudents: (name: string) => request<FoundStudent[]>("/admin/students/find", "POST", { name }),
  findAccounts: (email: string) => request<Account[]>("/admin/accounts/find", "POST", { email }),
  deleteAccount: (id: number) => request<unknown>(`/admin/accounts/${id}/delete`, "POST"),
  families: () => request<Family[]>("/admin/families"),
  createFamily: (seats: number, label: string, students: number[] = []) =>
    request<NewLink>("/admin/families", "POST", { seats, label: label || null, student_ids: students }),
  carryOver: () => request<CarryOver>("/admin/families/carry-over", "POST"),
  replaceLink: (id: number) => request<NewLink>(`${family(id)}/link`, "POST"),
  unlock: (id: number) => request<unknown>(`${family(id)}/unlock`, "POST"),
  setSeats: (id: number, seats: number) => request<unknown>(`${family(id)}/seats`, "POST", { seats }),
  addChild: (id: number, student: number) =>
    request<unknown>(`${family(id)}/children`, "POST", { student_id: student }),
  removeChild: (id: number, student: number) =>
    request<unknown>(`${family(id)}/children/${student}/remove`, "POST"),
  removeMember: (id: number, user: number) => request<unknown>(`${family(id)}/members/${user}/remove`, "POST"),
};
