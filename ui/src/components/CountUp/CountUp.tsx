import { useEffectEvent, useLayoutEffect, useRef } from "react";

const NUMBER = /\d[\d,]*(?:\.\d+)?/;
const DELAY_MS = 260; // starts as the vitals finish rising into place
const DURATION_MS = 1100;

function motionAllowed(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** The first number in a string, written out at a given progress, in the same shape (decimals, commas). */
function frame(text: string, progress: number): string {
  const m = NUMBER.exec(text);
  if (!m) return text;
  const target = Number(m[0].replace(/,/g, ""));
  const decimals = m[0].includes(".") ? m[0].length - m[0].indexOf(".") - 1 : 0;
  const shown = (target * progress).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    useGrouping: m[0].includes(","),
  });
  return text.slice(0, m.index) + shown + text.slice(m.index + m[0].length);
}

/**
 * A figure that counts up once, the first time it appears. The real text is always what React
 * renders; the animation only borrows that text node for a second, so a refetch, a screen reader
 * or a test never sees anything but the true value. Reduced motion shows the value at once.
 */
export function CountUp({ text }: { text: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const latest = useEffectEvent(() => text); // a refetch mid-count lands on the newest value
  const played = useRef(false);

  useLayoutEffect(() => {
    const node = ref.current?.firstChild;
    if (played.current || !node || !NUMBER.test(text) || !motionAllowed()) return;
    node.nodeValue = frame(text, 0);
    let raf = 0;
    const start = performance.now() + DELAY_MS;
    const tick = (now: number) => {
      const t = Math.min(1, Math.max(0, (now - start) / DURATION_MS));
      const eased = t === 1 ? 1 : 1 - 2 ** (-10 * t); // exponential ease-out
      node.nodeValue = t === 1 ? latest() : frame(latest(), eased);
      if (t < 1) raf = requestAnimationFrame(tick);
      else played.current = true; // only a finished count-up counts, so a remount in dev mode runs it again
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      node.nodeValue = latest();
    };
  }, [text]);

  return <span ref={ref}>{text}</span>;
}
