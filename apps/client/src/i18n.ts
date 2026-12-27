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

/** Format a calendar date such as 2026-12-27 without shifting it to another time zone. */
export function formatDate(language: Language, day: string) {
  const locale = language === "ar" ? "ar-JO-u-nu-latn" : "en-GB";
  return new Intl.DateTimeFormat(locale, {
    weekday: "long", day: "numeric", month: "long", timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));
}
