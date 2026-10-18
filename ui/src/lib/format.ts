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
