export interface User { user_id: number; role: string; name: string | null }
export interface Child { child_id: string; name: string }
export interface HomeworkItem {
  /** An announcement can be published for several subjects. Empty when the class covers every subject. */
  subjects: string[]; title: string | null; source_link: string | null; published_on: string;
  /** The school day whose summary has the post. A post after the last school day keeps its own day. */
  summary_date: string;
}
export type Topic = "homework" | "lessons";
/** The days that a week's summary covers. The posts of days off after the last one are new. */
export interface Week { first: string; last: string }
export interface TopicAnswer {
  /** "partial" found nothing, and could check only some of the subjects. */
  status: "found" | "empty" | "partial" | "unverified" | "no_classes";
  assignments: HomeworkItem[];
  summary_date: string;
  unverified_subjects: string[];
  updated_at: string | null;
  /** What teachers announced in the same period. The answers to both questions list it. */
  exams: HomeworkItem[];
  announcements: HomeworkItem[];
  /** Set when the answer covers a whole week, until the summary date. Its posts start with the newest day. */
  week: Week | null;
  /** The name of the holiday on the summary date. */
  holiday: string | null;
}

export type Progress = "joined" | "skipped";
export interface ChildClass { class_id: number; subject: string; status: Progress | null; link: string; code: string }

export interface MessageStatus {
  /** The account teaches a class now, so it has an inbox. */
  teaches: boolean;
  unread_as_teacher: number;
  unread_by_child: Record<string, number>;
}
export const NO_MESSAGES: MessageStatus = { teaches: false, unread_as_teacher: 0, unread_by_child: {} };
export interface SubjectTeacher {
  class_id: number; subject: string; teacher: string;
  /** The teacher has opened the app, so a message reaches them. */
  active: boolean;
  started: boolean; unread: number;
}
export interface Message {
  message_id: number; from_teacher: boolean; mine: boolean;
  /** Empty when the account has no name or was deleted. */
  sender: string | null;
  text: string; sent_at: string;
}
export interface Conversation {
  student: string; grade: string; section: string; subject: string; teacher: string;
  can_write: boolean; messages: Message[]; older_hidden: boolean;
}
export interface InboxItem {
  conversation_id: number; student: string; grade: string; section: string; subject: string; unread: number;
  last_text: string; last_from_teacher: boolean; last_at: string;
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

const child = (id: string) => `/children/${encodeURIComponent(id)}`;
/** Each side reads a conversation and writes to it at one address. */
export const conversationPath = {
  family: (childId: string, classId: number) => `${child(childId)}/teachers/${classId}/messages`,
  teacher: (id: number) => `/teacher/conversations/${id}`,
};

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
  /** A day without school always answers with the week. */
  ask: (childId: string, topic: Topic, week: boolean) =>
    request<TopicAnswer>(`${child(childId)}/${topic}${week ? "?period=week" : ""}`),
  classes: (childId: string) => request<ChildClass[]>(`${child(childId)}/classes`),
  setClass: (childId: string, classId: number, status: Progress) =>
    request<unknown>(`${child(childId)}/classes/${classId}`, "POST", { status }),
  messageStatus: () => request<MessageStatus>("/messages/status"),
  teachers: (childId: string) => request<SubjectTeacher[]>(`${child(childId)}/teachers`),
  inbox: () => request<InboxItem[]>("/teacher/conversations"),
  conversation: (path: string) => request<Conversation>(path),
  sendMessage: (path: string, text: string) => request<Conversation>(path, "POST", { text }),
};
