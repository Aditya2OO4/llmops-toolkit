// Locale formatting of times (no words here; wording lives in src/copy/en.ts).

const time = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });
const dayTime = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** "14:02" today, "Oct 9, 14:02" on other days. `ts` is epoch seconds. */
export function clockTime(ts: number, now: number = Date.now() / 1000): string {
  const d = new Date(ts * 1000);
  const sameDay = new Date(now * 1000).toDateString() === d.toDateString();
  return (sameDay ? time : dayTime).format(d);
}

/** 0.992 -> "99.2%". Never rounds a ratio below 1 up to "100%". */
export function percent(ratio: number): string {
  const p = Math.floor(ratio * 1000) / 10;
  return `${p.toLocaleString("en-US", { maximumFractionDigits: 1 })}%`;
}

/** Percentage-point difference between two ratios: "0.3%". */
export function pointDiff(a: number, b: number): string {
  return `${(Math.abs(a - b) * 100).toLocaleString("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 })}%`;
}

/** Seconds like the product mockups ("0.8 s", "3.1 s"); only very fast steps in ms ("45 ms"). */
export function duration(ms: number): string {
  if (ms < 100) return `${Math.round(ms).toLocaleString("en-US")} ms`;
  const s = ms / 1000;
  return `${s.toLocaleString("en-US", { maximumFractionDigits: s < 10 ? 1 : 0 })} s`;
}

/** 1.42 -> "$1.42", 0.0041 -> "$0.0041", 0 -> "$0". Small amounts keep two significant digits. */
export function money(usd: number): string {
  if (usd === 0) return "$0";
  if (Math.abs(usd) >= 0.01) {
    return `$${usd.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  return `$${usd.toLocaleString("en-US", { maximumSignificantDigits: 2 })}`;
}
