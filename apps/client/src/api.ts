export interface User { user_id: number; role: string; name: string | null }
export interface Child { child_id: string; name: string }
export interface HomeworkItem {
  subject: string; title: string | null; source_link: string | null; published_on: string;
}
export type Topic = "homework" | "lessons";
export interface TopicAnswer {
  /** "partial" found nothing, and could check only some of the subjects. */
  status: "found" | "empty" | "partial" | "unverified" | "no_classes";
  assignments: HomeworkItem[];
  summary_date: string;
  unverified_subjects: string[];
  updated_at: string | null;
}

export type Progress = "joined" | "skipped";
export interface ChildClass { class_id: number; subject: string; status: Progress | null; link: string; code: string }

export interface InvitationReply {
  status:
    | "invalid" | "locked" | "accounts_full" | "first_child" | "known_child" | "member"
    | "not_matched" | "seats_full";
  children: string[];
  seats_left: number;
  attempts_left: number | null;
}

export class ApiError extends Error {
  /** The code is present when the server names the reason, as administrator routes do. */
  constructor(readonly status: number, readonly code?: string) {
    super(`Request failed with status ${status}`);
  }
}

export async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body === undefined || body instanceof Blob ? undefined : { "Content-Type": "application/json" },
    body: body === undefined || body instanceof Blob ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    const reply = await response.json().catch(() => null);
    throw new ApiError(response.status, reply?.detail?.code);
  }
  return (await response.json()) as T;
}

// The server keeps the session in an HTTP-only cookie, so no token passes through this code.
export const api = {
  config: () => request<{ google_client_id: string }>("/client-config"),
  nonce: () => request<{ nonce: string }>("/auth/nonce", "POST"),
  signIn: (credential: string) => request<unknown>("/auth/google", "POST", { credential, client: "web" }),
  signOut: () => request<unknown>("/auth/sign-out", "POST"),
  me: () => request<User>("/me"),
  children: () => request<Child[]>("/children"),
  invitation: (invite: string) => request<InvitationReply>("/family/invitation", "POST", { invite }),
  familyName: (invite: string, name: string) =>
    request<InvitationReply>("/family/name", "POST", { invite, name }),
  ask: (childId: string, topic: Topic) =>
    request<TopicAnswer>(`/children/${encodeURIComponent(childId)}/${topic}`),
  classes: (childId: string) => request<ChildClass[]>(`/children/${encodeURIComponent(childId)}/classes`),
  setClass: (childId: string, classId: number, status: Progress) =>
    request<unknown>(`/children/${encodeURIComponent(childId)}/classes/${classId}`, "POST", { status }),
};
