import { useEffect, useRef } from "react";

/** "g" then a letter opens a screen of the current app (UI_PHASES U7). Listed on Advanced. */
export const GO_KEYS: Record<string, string> = { o: "", a: "/attention", r: "/requests", i: "/ai", m: "/map", q: "/quality", n: "/alerts" };
const WINDOW_MS = 1500; // time allowed between "g" and the letter

/** Typing in a field, or holding a modifier, is never a shortcut. */
export function isTyping(e: KeyboardEvent): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return true;
  const el = e.target as HTMLElement | null;
  if (!el || typeof el.closest !== "function") return false;
  return Boolean(el.isContentEditable || el.closest("input, textarea, select"));
}

export function useGoShortcuts(app: string | undefined, go: (suffix: string) => void) {
  const latest = useRef(go); // the screen re-renders while polling; keep "g" armed across renders
  latest.current = go;
  useEffect(() => {
    if (!app) return;
    let armedAt = 0;
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e)) return;
      const key = e.key.toLowerCase();
      if (armedAt && Date.now() - armedAt <= WINDOW_MS && key in GO_KEYS) {
        armedAt = 0;
        e.preventDefault();
        latest.current(GO_KEYS[key] as string);
        return;
      }
      armedAt = key === "g" && !e.shiftKey ? Date.now() : 0;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [app]);
}
