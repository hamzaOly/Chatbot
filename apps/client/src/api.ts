export interface User { user_id: number; role: string; name: string | null }
export interface Child { child_id: string; name: string }
export interface HomeworkItem { title: string; source_link: string; published_on: string }
export type Topic = "homework" | "lessons";
export interface TopicAnswer {
  status: "found" | "empty" | "unverified";
  assignments: HomeworkItem[];
  summary_date: string;
}

export interface InvitationReply {
  status:
    | "invalid" | "locked" | "accounts_full" | "first_child" | "known_child" | "member"
    | "not_matched" | "seats_full";
  children: string[];
  seats_left: number;
  attempts_left: number | null;
}

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(`Request failed with status ${status}`);
  }
}

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new ApiError(response.status);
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
};
