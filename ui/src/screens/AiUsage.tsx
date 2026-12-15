import { Link, Navigate, useParams } from "react-router-dom";
import { useAi, useApps, useSeries } from "../api/hooks";
import type { AiGroup, AiUsage as Usage } from "../api/models";
import { BarList, type BarItem } from "../components/BarList/BarList";
import { CostChart } from "../components/CostChart/CostChart";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { EmptyState, ErrorState } from "../components/States/States";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { clockTime, duration, money } from "../lib/format";
import { useViewQuery } from "../lib/url";
import styles from "./AiUsage.module.css";

/** "You spent $3.38 ... That is 2.4 times the usual $1.40." - the comparison is part of the answer (P5). */
export function spendText(u: Usage, rangeWords: string): [string, string, string] {
  const t = en.ai.answer;
  const { cost_usd: cost, usual_cost_usd: usual, calls, per_request_usd: per } = u.spend;
  let compare = en.overview.noUsual;
  if (usual !== null && usual > 0) {
    const ratio = cost / usual;
    compare = t.same(money(usual));
    // Calm by default (P4): "times" only for a real jump, small differences in soft words.
    if (ratio >= 1.15) compare = t.bitMore(money(usual));
    if (ratio >= 1.5) compare = t.times(ratio.toFixed(1), money(usual));
    if (ratio <= 0.85) compare = t.less(money(usual));
  }
  return [t.spent(money(cost), rangeWords), compare, t.detail(calls, per === null ? null : money(per))];
}

function bars(groups: AiGroup[], version: boolean): BarItem[] {
  return groups.map((g) => ({
    key: `${g.provider ?? ""}/${g.name}`,
    name: version && !g.name ? en.ai.noVersion : g.name,
    note: g.provider ?? undefined,
    value: g.cost_usd,
    valueText: money(g.cost_usd),
    detail: en.ai.group(g.calls, g.typical_ms === null ? null : duration(g.typical_ms), g.failed),
  }));
}

/** "Where do my time and money go?" - spend with its usual, spend over time, by model and prompt
 * version, the most expensive requests (PRODUCT_UX 5.5). */
export function AiUsage() {
  const { app = "" } = useParams();
  const { env, range, keep } = useViewQuery();
  const usage = useAi(app, env, range);
  const cost = useSeries(app, env, range, "ai_cost_usd");
  const apps = useApps();
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;
  const now = Math.max(usage.dataUpdatedAt, cost.dataUpdatedAt) / 1000; // ages are as of the last fetch
  const rangeWords = en.inRange[range];

  return (
    <>
      <ScreenTitle question={en.questions.ai} />
      <div className={styles.screen} aria-busy={usage.isPending}>
        {usage.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : usage.isError ? (
          <ErrorState error={usage.error} onRetry={() => void usage.refetch()} />
        ) : usage.data.spend.calls === 0 ? (
          <>
            <p className={styles.headline}>{en.ai.answer.none(rangeWords)}</p>
            <EmptyState body={en.ai.answer.noneDetail} />
          </>
        ) : (
          <>
            <div className={styles.answer} aria-live="polite">
              {spendText(usage.data, rangeWords).map((line, i) => (
                <p key={i} className={[styles.headline, styles.lead, styles.detail][i]}>
                  {line}
                </p>
              ))}
            </div>
            <section aria-labelledby="cost-title" className={styles.section}>
              <h2 id="cost-title" className={styles.title}>
                {en.ai.chart.title}
              </h2>
              {cost.data ? <CostChart series={cost.data} range={range} now={now} /> : null}
            </section>
            <div className={styles.pair}>
              <BarList title={en.ai.byModel} items={bars(usage.data.by_model, false)} />
              <BarList title={en.ai.byVersion} items={bars(usage.data.by_prompt_version, true)} />
            </div>
            <Expensive usage={usage.data} now={now} keep={keep()} />
          </>
        )}
      </div>
    </>
  );
}

function Expensive({ usage, now, keep }: { usage: Usage; now: number; keep: string }) {
  const t = en.ai.expensive;
  return (
    <section aria-labelledby="expensive-title" className={styles.section}>
      <h2 id="expensive-title" className={styles.title}>
        {t.title}
      </h2>
      {usage.expensive.length === 0 ? (
        <p className={styles.detail}>{t.none}</p>
      ) : (
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">{t.columns.when}</th>
              <th scope="col">{t.columns.what}</th>
              <th scope="col">{t.columns.model}</th>
              <th scope="col" className={styles.num}>
                {t.columns.cost}
              </th>
            </tr>
          </thead>
          <tbody>
            {usage.expensive.map((r) => (
              <tr key={r.trace_id}>
                <td className={styles.muted}>{clockTime(r.ts, now)}</td>
                <td>
                  <Link className={styles.open} to={`/requests/${r.trace_id}${keep}`}>
                    {r.what ?? t.notRequest}
                  </Link>
                  {r.calls > 1 ? <span className={styles.muted}> {t.calls(r.calls)}</span> : null}
                </td>
                <td className={styles.muted}>{r.model}</td>
                <td className={styles.num}>{money(r.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
