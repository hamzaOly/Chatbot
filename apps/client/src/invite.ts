const STORAGE_KEY = "al-safwa-invite";
const PREFIX = "#invite=";

/**
 * Take the invitation from the address, then remove it from the address bar. It survives a
 * reload in this tab only, until the family finishes.
 */
export function readInvite(): string | null {
  const fromAddress = window.location.hash.startsWith(PREFIX)
    ? window.location.hash.slice(PREFIX.length)
    : null;
  try {
    if (fromAddress) sessionStorage.setItem(STORAGE_KEY, fromAddress);
  } catch {
    // Storage can be blocked. The invitation then lasts until the page closes.
  }
  if (fromAddress !== null) {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  try {
    return fromAddress || sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return fromAddress || null;
  }
}

export function forgetInvite() {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing was stored.
  }
}
