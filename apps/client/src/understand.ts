import type { Child, Topic } from "./api";
import { vocabularies } from "./i18n";

export type SmallTalk = "hello" | "welcomeBack" | "notUnderstood" | "onlyCurrentDay";
export type Meaning = { children: Child[]; topics: Topic[] } | { reply: SmallTalk };

const letters: Record<string, string> = Object.assign({}, ...vocabularies.map((item) => item.letters));

/** Remove marks and unify spelling variants, so common ways to write a word compare equal. */
function normalize(text: string) {
  const plain = text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  return Array.from(plain, (letter) => letters[letter] ?? letter).join("");
}

const split = (text: string) => normalize(text).split(/[^\p{L}\p{N}]+/u).filter(Boolean);

type WordList = "homework" | "lessons" | "ignored" | "otherDays" | "greetings" | "thanks" | "prefixes";
const list = (name: WordList) => vocabularies.flatMap((item) => (item[name] as string[]).map(normalize));
const words = {
  homework: list("homework"), lessons: list("lessons"), ignored: list("ignored"),
  otherDays: list("otherDays"), greetings: list("greetings"), thanks: list("thanks"),
  prefixes: ["", ...list("prefixes")],
};

/**
 * Work out what a typed question asks with keyword rules, without a language model.
 * A question without a name is about the selected child. A name without a topic, as in
 * "and Omar?", repeats the previous topics.
 */
export function understand(text: string, children: Child[], selected: Child, previous: Topic[]): Meaning {
  const tokens = split(text).filter((token) => !words.ignored.some((word) => token.includes(word)));
  const contains = (stems: string[]) => tokens.some((token) => stems.some((stem) => token.includes(stem)));
  const equals = (list: string[]) => tokens.some((token) => list.includes(token));

  // Siblings share their family names, so only the first name identifies a child.
  const named = children.filter((child) => {
    const [first] = split(child.name);
    return first && equals(words.prefixes.map((prefix) => prefix + first));
  });
  const topics = (["lessons", "homework"] as const).filter((topic) => contains(words[topic]));

  if (contains(words.otherDays)) return { reply: "onlyCurrentDay" };
  if (topics.length) return { children: named.length ? named : [selected], topics };
  if (named.length && previous.length) return { children: named, topics: previous };
  if (equals(words.thanks)) return { reply: "welcomeBack" };
  if (equals(words.greetings)) return { reply: "hello" };
  return { reply: "notUnderstood" };
}
