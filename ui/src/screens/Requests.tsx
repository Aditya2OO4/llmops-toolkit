import { CheckCircle2, OctagonX } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { useApps, useRequests } from "../api/hooks";
import type { RequestRow, RequestTab } from "../api/models";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { EmptyState, ErrorState } from "../components/States/States";
import { Tabs } from "../components/Tabs/Tabs";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { clockTime, duration, money } from "../lib/format";
import { useViewQuery } from "../lib/url";
import styles from "./Requests.module.css";

const TABS: RequestTab[] = ["failed", "slowest", "recent"];
const PAGE = 20;
const MAX = 100; // the API returns at most 100 rows per call

/** "Which requests failed or were slow?" - Failed / Slowest / Recent; each row opens its story. */
export function Requests() {
  const { app = "" } = useParams();
  const { env, range, keep } = useViewQuery();
  const [params, setParams] = useSearchParams();
  const tabParam = params.get("tab");
  const tab: RequestTab = tabParam === "slowest" || tabParam === "recent" ? tabParam : "failed";
  const route = params.get("route") ?? undefined;
  const [limit, setLimit] = useState(PAGE);
  const list = useRequests(app, { env, range, tab, route, limit });
  const apps = useApps();
  const t = en.requests;

  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;

  function setParam(key: string, value: string | undefined) {
    const p = new URLSearchParams(params);
    if (value) p.set(key, value);
    else p.delete(key);
    setLimit(PAGE);
    setParams(p, { replace: true });
  }

  const to = route ? t.answer.to(route) : "";
  const inRange = en.inRange[range];
  const data = list.data;
  const answer = data
    ? tab === "slowest"
      ? t.answer.slowest(data.total, to, inRange, duration(data.items[0]?.duration_ms ?? 0))
      : t.answer[tab](data.total, to, inRange)
    : "";

  return (
    <>
      <ScreenTitle question={en.questions.requests} />
      <div className={styles.screen} aria-busy={list.isPending}>
        {list.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => void list.refetch()} />
        ) : (
          <>
            <div className={styles.answer} aria-live="polite">
              <p className={styles.headline}>{answer}</p>
              {list.data.total ? <p className={styles.detail}>{t.answer.order[tab]}</p> : null}
            </div>
            {route ? (
              <p className={styles.filter}>
                {t.onlyRoute(route)}{" "}
                <button type="button" className={styles.link} onClick={() => setParam("route", undefined)}>
                  {t.allRoutes}
                </button>
              </p>
            ) : null}
            <Tabs label={t.tabs} keys={TABS} names={t.tab} selected={tab} onSelect={(k) => setParam("tab", k === "failed" ? undefined : k)}>
              {list.data.items.length ? (
                <>
                  <RequestTable rows={list.data.items} now={list.dataUpdatedAt / 1000} keep={keep()} />
                  {list.data.next_cursor && limit < MAX ? (
                    <button type="button" className={styles.more} onClick={() => setLimit((l) => Math.min(l + PAGE, MAX))}>
                      {t.more}
                    </button>
                  ) : null}
                  {list.data.total > list.data.items.length ? (
                    <p className={styles.detail}>{t.shown(list.data.items.length, list.data.total)}</p>
                  ) : null}
                </>
              ) : (
                <EmptyState
                  body={answer}
                  action={tab === "recent" ? undefined : { label: t.seeRecent, to: `?${new URLSearchParams({ ...Object.fromEntries(params), tab: "recent" })}` }}
                />
              )}
            </Tabs>
          </>
        )}
      </div>
    </>
  );
}

/** Real tabular data, so a real table; on phones each row stacks (CSS). The request cell links to its story. */
function RequestTable({ rows, now, keep }: { rows: RequestRow[]; now: number; keep: string }) {
  const c = en.requests.columns;
  const t = en.requests;
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th scope="col">{c.when}</th>
          <th scope="col">{c.what}</th>
          <th scope="col" className={styles.num}>
            {c.took}
          </th>
          <th scope="col">{c.result}</th>
          <th scope="col" className={styles.num}>
            {c.cost}
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.trace_id} className={styles.row}>
            <td className={styles.when}>
              <time dateTime={new Date(r.ts * 1000).toISOString()}>{clockTime(r.ts, now)}</time>
            </td>
            <td className={styles.what}>
              <Link className={styles.open} to={`/requests/${r.trace_id}${keep}`}>
                {r.method} {r.route}
              </Link>
            </td>
            <td className={styles.num}>{duration(r.duration_ms)}</td>
            <td>
              {r.outcome === "failed" ? (
                <span className={`${styles.result} ${styles.bad}`}>
                  <OctagonX aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
                  {t.failed(r.status)}
                </span>
              ) : (
                <span className={styles.result}>
                  <CheckCircle2 aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
                  {t.worked}
                </span>
              )}
            </td>
            <td className={`${styles.num} ${styles.cost}`}>{r.ai_cost_usd === null ? t.noAi : money(r.ai_cost_usd)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
