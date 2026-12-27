import { request } from "./api";

export interface SectionCount { grade: string; section: string; students: number }
export interface Term { name: string; starts_on: string; ends_on: string; sections: SectionCount[] }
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
export interface Account {
  user_id: number; role: string; status: string; last_sign_in_at: string | null; family_ids: number[];
}
export interface CarryOver { families: number; children: number; families_to_review: number[] }

const family = (id: number) => `/admin/families/${id}`;

export const adminApi = {
  term: () => request<Term | null>("/admin/term"),
  setTerm: (body: { name: string; starts_on: string; ends_on: string }) =>
    request<Term>("/admin/term", "POST", body),
  checkList: (file: Blob) => request<CheckedList>("/admin/students/check", "POST", file),
  importList: (file: Blob, expected: Changes) => {
    const query = new URLSearchParams(Object.entries(expected).map(([key, value]) => [key, String(value)]));
    return request<Term>(`/admin/students/import?${query}`, "POST", file);
  },
  findStudents: (name: string) => request<FoundStudent[]>("/admin/students/find", "POST", { name }),
  findAccounts: (email: string) => request<Account[]>("/admin/accounts/find", "POST", { email }),
  deleteAccount: (id: number) => request<unknown>(`/admin/accounts/${id}/delete`, "POST"),
  families: () => request<Family[]>("/admin/families"),
  createFamily: (seats: number, label: string) =>
    request<NewLink>("/admin/families", "POST", { seats, label: label || null }),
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
