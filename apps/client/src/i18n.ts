import ar from "./locales/ar.json";
import en from "./locales/en.json";

export type Language = "ar" | "en";
export type TextKey = Exclude<keyof typeof en, "vocabulary">;

const texts: Record<Language, Record<TextKey, string>> = { ar, en };
/** Words the chat recognizes. Parents may mix languages, so both lists always apply. */
export const vocabularies = [ar.vocabulary, en.vocabulary];

const STORAGE_KEY = "al-safwa-language";

/** Arabic is the default. English applies only after the user chooses it. */
export function savedLanguage(): Language {
  try {
    return localStorage.getItem(STORAGE_KEY) === "en" ? "en" : "ar";
  } catch {
    return "ar";
  }
}

export function saveLanguage(language: Language) {
  try {
    localStorage.setItem(STORAGE_KEY, language);
  } catch {
    // Storage can be blocked. The choice then lasts until the page closes.
  }
}

export function translate(language: Language, key: TextKey, values: Record<string, string> = {}) {
  return texts[language][key].replace(/\{(\w+)\}/g, (match, name: string) => values[name] ?? match);
}

/** Text for a code from the server, or the fallback when the code is new. */
export function codeKey(prefix: "error" | "row", code: string | undefined, fallback: TextKey): TextKey {
  const key = `${prefix}_${code}`;
  return key in en ? (key as TextKey) : fallback;
}

const locales: Record<Language, string> = { ar: "ar-JO-u-nu-latn", en: "en-GB" };

/** Format a moment in the school's time, wherever the reader is. */
export function formatTime(language: Language, moment: string) {
  return new Intl.DateTimeFormat(locales[language], {
    weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit", timeZone: "Asia/Amman",
  }).format(new Date(moment));
}

/** Format a calendar date such as 2026-12-27 without shifting it to another time zone. */
export function formatDate(language: Language, day: string, withYear = false) {
  return new Intl.DateTimeFormat(locales[language], {
    day: "numeric", month: "long", timeZone: "UTC",
    ...(withYear ? { year: "numeric" } : { weekday: "long" }),
  }).format(new Date(`${day}T00:00:00Z`));
}

/** Format the first and last day of a period in short: "27 – 31 December". */
export function formatDays(language: Language, first: string, last: string) {
  return new Intl.DateTimeFormat(locales[language], { day: "numeric", month: "long", timeZone: "UTC" })
    .formatRange(new Date(`${first}T00:00:00Z`), new Date(`${last}T00:00:00Z`));
}

const dayParts = ["weekday", "day", "month"] as const;

/** Format a calendar date inside a sentence, without a comma: "Thursday", "Thursday 24", or "Thursday 24 December". */
export function formatDay(language: Language, day: string, last: (typeof dayParts)[number] = "month") {
  const parts = new Intl.DateTimeFormat(locales[language], {
    weekday: "long", day: "numeric", month: "long", timeZone: "UTC",
  }).formatToParts(new Date(`${day}T00:00:00Z`));
  return dayParts.slice(0, dayParts.indexOf(last) + 1)
    .map((type) => parts.find((part) => part.type === type)?.value).join(" ");
}
