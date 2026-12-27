import { useEffect, useRef } from "react";

/**
 * Do the work after a delay, again after every pause, and as soon as the page is visible again.
 * A hidden page asks the server for nothing. The work handles its own errors.
 */
export function useRefresh(work: () => Promise<void>, seconds: number, delay = 0) {
  useEffect(() => {
    let running = false;
    let stopped = false;
    const run = async () => {
      if (running || stopped || document.hidden) return;
      running = true;
      clearTimeout(timer);
      await work();
      running = false;
      if (!stopped) timer = setTimeout(run, seconds * 1000);
    };
    let timer = setTimeout(run, delay * 1000);
    document.addEventListener("visibilitychange", run);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", run);
    };
  }, [work, seconds, delay]);
}

const stepOf = (state: unknown) => (state as { step?: number } | null)?.step ?? 0;

/**
 * Give an open view its own step in the browser's history, so the phone's Back button closes the
 * view instead of leaving the site. Returns what the view's own Back button does.
 */
export function useBackButton(close: () => void) {
  const latest = useRef(close);
  latest.current = close;
  const leaving = useRef(false);
  useEffect(() => {
    const step = stepOf(window.history.state) + 1;
    window.history.pushState({ step }, "");
    const moved = (event: PopStateEvent) => { if (stepOf(event.state) < step) latest.current(); };
    window.addEventListener("popstate", moved);
    return () => window.removeEventListener("popstate", moved);
  }, []);
  return () => {
    if (leaving.current) return; // A second quick press must not go back further than this view.
    leaving.current = true;
    window.history.back();
  };
}
