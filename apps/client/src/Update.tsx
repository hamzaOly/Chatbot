import { useCallback, useState } from "react";
import type { TextKey } from "./i18n";
import { hasUnsentText } from "./Messages";
import { useRefresh } from "./refresh";

const CHECK_SECONDS = 60;

/** The site's own files that a page loads. Their names change with their contents, so they tell the version. */
const builtFiles = (page: Document) =>
  [...page.querySelectorAll("script[src^='/assets/'], link[href^='/assets/']")]
    .map((file) => file.getAttribute("src") ?? file.getAttribute("href")).join(" ");

/** Whether the server has a newer page than the open one. */
async function isOutdated(): Promise<boolean> {
  try {
    const response = await fetch("/", { cache: "no-cache" });
    if (!response.ok) return false;
    const latest = builtFiles(new DOMParser().parseFromString(await response.text(), "text/html"));
    // Another page can answer in place of the site, such as the sign-in page of a Wi-Fi network.
    return latest !== "" && latest !== builtFiles(document);
  } catch {
    return false; // The server cannot be reached now, and the next check comes soon.
  }
}

/** Offers a newer version of the site. The reader decides when to load it, because that clears the chat. */
export function UpdateBar({ t }: { t: (key: TextKey) => string }) {
  const [outdated, setOutdated] = useState(false);
  const check = useCallback(async () => { if (await isOutdated()) setOutdated(true); }, []);
  useRefresh(check, CHECK_SECONDS, CHECK_SECONDS);

  function update() {
    if (hasUnsentText() && !window.confirm(t("confirmUpdate"))) return;
    window.location.reload();
  }

  if (!outdated) return null;
  return (
    <div className="notice good update" role="status">
      <span>{t("newVersion")}</span>
      <button className="primary" onClick={update}>{t("update")}</button>
    </div>
  );
}
