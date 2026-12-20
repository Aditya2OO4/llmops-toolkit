import { useEffect, useState } from "react";

const WIDE = "(min-width: 768px)"; // the map pictures need room; below it (or at 200% zoom) lists are shown

/** True when there is room for a map picture. */
export function useWide(): boolean {
  const query = () => (typeof window.matchMedia === "function" ? window.matchMedia(WIDE).matches : true);
  const [wide, setWide] = useState(query);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const list = window.matchMedia(WIDE);
    const onChange = () => setWide(list.matches);
    list.addEventListener("change", onChange);
    onChange();
    return () => list.removeEventListener("change", onChange);
  }, []);
  return wide;
}
