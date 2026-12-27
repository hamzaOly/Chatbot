interface GoogleId {
  initialize(options: { client_id: string; nonce: string; callback: (reply: { credential: string }) => void }): void;
  renderButton(parent: HTMLElement, options: Record<string, string | number>): void;
}

declare global {
  interface Window { google?: { accounts: { id: GoogleId } } }
}

let loading: Promise<GoogleId> | undefined;

/** Load Google Identity Services once. A failed load can be tried again. */
export function loadGoogle(): Promise<GoogleId> {
  if (window.google) return Promise.resolve(window.google.accounts.id);
  loading ??= new Promise<GoogleId>((resolve, reject) => {
    const script = document.createElement("script");
    const fail = () => {
      loading = undefined;
      script.remove();
      reject(new Error("Google sign-in did not load."));
    };
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => (window.google ? resolve(window.google.accounts.id) : fail());
    script.onerror = fail;
    document.head.append(script);
  });
  return loading;
}
