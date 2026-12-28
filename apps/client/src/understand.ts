import type { Child, Topic } from "./api";
import { vocabularies } from "./i18n";

export type SmallTalk = "hello" | "welcomeBack" | "notUnderstood" | "onlyThisWeek" | "whichTopic";
/** What a question asks about a child: the current day, or the whole week. */
export interface Asked { topics: Topic[]; week: boolean }
export type Meaning =
  | Asked & { children: Child[] } | { enroll: Child } | { write: Child } | { reply: SmallTalk; child?: Child };

const letters: Record<string, string> = Object.assign({}, ...vocabularies.map((item) => item.letters));

/** Remove marks and unify spelling variants, so common ways to write a word compare equal. */
export function normalize(text: string) {
  const plain = text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
    .replace(/[\u0660-\u0669]/g, (digit) => String(digit.charCodeAt(0) - 0x660)); // Arabic digits
  return Array.from(plain, (letter) => letters[letter] ?? letter).join("");
}

const split = (text: string) => normalize(text).split(/[^\p{L}\p{N}]+/u).filter(Boolean);

type WordList =
  | "homework" | "lessons" | "classes" | "teachers" | "ignored" | "week" | "otherWeeks" | "otherDays" | "greetings"
  | "thanks" | "prefixes" | "compoundNames";
const list = (name: WordList) => vocabularies.flatMap((item) => (item[name] as string[]).map(normalize));
const words = {
  homework: list("homework"), lessons: list("lessons"), classes: list("classes"), teachers: list("teachers"),
  ignored: list("ignored"), week: list("week"), otherWeeks: list("otherWeeks"), otherDays: list("otherDays"),
  greetings: list("greetings"), thanks: list("thanks"), prefixes: ["", ...list("prefixes")],
  compoundNames: list("compoundNames"),
};

/** The first name as written. Some first names have two words, and the list says which. */
export function firstName(fullName: string) {
  const parts = fullName.trim().split(/\s+/);
  return parts.slice(0, words.compoundNames.includes(normalize(parts[0])) ? 2 : 1).join(" ");
}

/** Find the children named in the text by full name, or else by first name. */
function findNamed(tokens: string[], children: Child[]) {
  let rest = ` ${tokens.join(" ")} `;
  const found = new Set<Child>();
  for (const child of children) {
    const full = ` ${split(child.name).join(" ")} `;
    if (full.trim() && rest.includes(full)) {
      found.add(child);
      rest = rest.replace(full, " "); // A father's name in it may equal a sibling's first name.
    }
  }
  const left = rest.split(" ").filter(Boolean);
  const candidates = new Set([...left, ...left.slice(1).map((word, index) => left[index] + word)]);
  for (const child of children) {
    const first = split(firstName(child.name)).join("");
    if (first && words.prefixes.some((prefix) => candidates.has(prefix + first))) found.add(child);
  }
  return children.filter((child) => found.has(child));
}

/**
 * Work out what a typed question asks with keyword rules, without a language model.
 * A question without a name is about the selected child. A name without a topic, as in
 * "and Omar?", repeats the previous question.
 */
export function understand(text: string, children: Child[], selected: Child, previous: Asked): Meaning {
  const tokens = split(text).filter((token) => !words.ignored.some((word) => token.includes(word)));
  const contains = (stems: string[]) => tokens.some((token) => stems.some((stem) => token.includes(stem)));
  const equals = (list: string[]) => tokens.some((token) => list.includes(token));

  const named = findNamed(tokens, children);
  const about = named.length ? named : [selected];
  const topics = (["lessons", "homework"] as const).filter((topic) => contains(words[topic]));
  const week = contains(words.week);

  if (contains(words.classes)) return { enroll: about[0] };
  // Homework that a teacher gave is a question about homework.
  if (!topics.length && contains(words.teachers)) return { write: about[0] };
  // The week shows each of its days, so its question may also name one.
  if (week ? equals(words.otherWeeks) : contains(words.otherDays)) return { reply: "onlyThisWeek" };
  if (topics.length) return { children: about, topics, week };
  if (week) return { children: about, topics: previous.topics.length ? previous.topics : ["lessons", "homework"], week };
  if (named.length && previous.topics.length) return { children: named, ...previous };
  if (named.length) return { reply: "whichTopic", child: named[0] };
  if (equals(words.thanks)) return { reply: "welcomeBack" };
  if (equals(words.greetings)) return { reply: "hello" };
  return { reply: "notUnderstood" };
}
