import { useCallback, useEffect, useState } from "react";
import type { Translate } from "./Admin";
import { adminApi, type ArchiveChoices, type ArchivedWeek } from "./adminApi";
import { ApiError } from "./api";
import { formatDays, type Language } from "./i18n";
import { ANNOUNCED, Posts, PostsByDay } from "./Posts";

const PARTS = [["lessons", "headingLessons"], ["homework", "headingHomework"], ...ANNOUNCED] as const;

/** The stored posts of one section and week, as its families see them. The administrator only reads here. */
export function Archive({ language, t, onSessionEnded }: { language: Language; t: Translate; onSessionEnded: () => void }) {
  const [choices, setChoices] = useState<ArchiveChoices | null>(null);
  const [chosen, setChosen] = useState<{ section?: number; week?: string }>({});
  const [found, setFound] = useState<ArchivedWeek | null>(null);
  const [failed, setFailed] = useState(false);
  // The latest week of the first section, until the administrator chooses. A choice that is gone starts over.
  const section = choices?.sections.find((item) => item.section_id === chosen.section) ?? choices?.sections[0];
  const week = choices?.weeks.find((item) => item.first === chosen.week) ?? choices?.weeks[0];

  const fail = useCallback((reason: unknown) => {
    if (reason instanceof ApiError && reason.status === 401) onSessionEnded();
    else setFailed(true);
  }, [onSessionEnded]);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setChoices(await adminApi.archive());
    } catch (reason) {
      fail(reason);
    }
  }, [fail]);
  useEffect(() => { void load(); }, [load]);

  // New choices are new objects, so trying again also reads the week again.
  useEffect(() => {
    if (!section || !week) return;
    let current = true; // A slow reply must not replace the posts of a newer choice.
    setFound(null);
    setFailed(false);
    adminApi.archivedWeek(section.section_id, week.first)
      .then((result) => { if (current) setFound(result); }, (reason) => { if (current) fail(reason); });
    return () => { current = false; };
  }, [section, week, fail]);

  const failure = (
    <>
      <p>{t("connectionError")}</p>
      <button className="primary" onClick={() => void load()}>{t("retry")}</button>
    </>
  );
  if (!choices) {
    return failed
      ? <main className="welcome" role="alert">{failure}</main>
      : <main className="welcome"><p role="status">{t("loading")}</p></main>;
  }
  const count = found && PARTS.reduce((sum, [part]) => sum + found[part].length, 0);
  return (
    <main className="admin">
      <section>
        <h2>{t("openArchive")}</h2>
        <p>{t(section && week ? "archiveHint" : "archiveNothing")}</p>
        {section && week && (
          <div className="fields">
            <label>{t("archiveSection")}
              <select
                value={section.section_id}
                onChange={(event) => setChosen({ ...chosen, section: Number(event.target.value) })}
              >
                {choices.sections.map((item) => (
                  <option key={item.section_id} value={item.section_id}>
                    {t("archiveSectionName", { grade: item.grade, section: item.section })}
                  </option>
                ))}
              </select>
            </label>
            <label>{t("archiveWeek")}
              <select value={week.first} onChange={(event) => setChosen({ ...chosen, week: event.target.value })}>
                {choices.weeks.map((item) => (
                  <option key={item.first} value={item.first}>{formatDays(language, item.first, item.last)}</option>
                ))}
              </select>
            </label>
          </div>
        )}
      </section>
      {section && week && (
        <section className="archived">
          {failed ? <div role="alert">{failure}</div> : (
            <p role="status">
              {count === null ? t("loading") : count ? t("archiveCount", { count: String(count) }) : t("archiveEmpty")}
            </p>
          )}
          {found && found.unverified_subjects.length > 0 && (
            <p>{t("notChecked", { subjects: found.unverified_subjects.join(t("listSeparator")) })}</p>
          )}
          {found && count !== 0 && PARTS.map(([part, heading]) => (
            <div key={part}>
              <h3>{t(heading)}</h3>
              {found[part].length === 0 ? <p>{t("archiveNone")}</p>
                : part === "lessons" || part === "homework"
                  ? <PostsByDay items={found[part]} week={found.week} dated language={language} t={t} />
                  : <Posts items={found[part]} label={t(heading)} language={language} t={t} />}
            </div>
          ))}
        </section>
      )}
    </main>
  );
}
