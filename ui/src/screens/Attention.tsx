import { useEffect, useRef } from "react";
import { Link, Navigate, useLocation, useParams, useSearchParams } from "react-router-dom";
import { useApps, useIgnoreClient, useInsights, useSnooze, waiting } from "../api/hooks";
import type { Insight } from "../api/models";
import { Disclosure } from "../components/Disclosure/Disclosure";
import { guardClient, InsightItem } from "../components/InsightItem/InsightItem";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { EmptyState, ErrorState } from "../components/States/States";
import { Tabs } from "../components/Tabs/Tabs";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { useViewQuery } from "../lib/url";
import styles from "./Attention.module.css";

type Tab = "open" | "resolved";
const TABS: Tab[] = ["open", "resolved"];

/** "What should I fix first?" - findings by severity then recency, each with evidence (PRODUCT_UX 5.2). */
export function Attention() {
  const { app = "" } = useParams();
  const { env, keep } = useViewQuery();
  const [params, setParams] = useSearchParams();
  const { hash } = useLocation();
  const tab: Tab = params.get("tab") === "resolved" ? "resolved" : "open";
  const open = useInsights(app, env, "open");
  const resolved = useInsights(tab === "resolved" ? app : undefined, env, "resolved");
  const snooze = useSnooze(app);
  const ignore = useIgnoreClient(app, env);
  const onlyGuard = params.get("show") === "unusual";
  const apps = useApps();
  const answerRef = useRef<HTMLDivElement>(null);
  const now = open.dataUpdatedAt / 1000; // as of the last fetch: snoozes and ages follow each poll
  const t = en.attention;

  // A link from Overview names one finding (#ins_...): bring it into view and focus it, once.
  const jumped = useRef(false);
  useEffect(() => {
    if (jumped.current || !hash || !open.data) return;
    jumped.current = true;
    const el = document.getElementById(decodeURIComponent(hash.slice(1)));
    el?.scrollIntoView({ block: "start" });
    el?.focus({ preventScroll: true });
  }, [hash, open.data]);

  function select(next: Tab) {
    const p = new URLSearchParams(params);
    if (next === "open") p.delete("tab");
    else p.set("tab", next);
    setParams(p, { replace: true });
  }

  function toggleGuard() {
    const p = new URLSearchParams(params);
    if (onlyGuard) p.delete("show");
    else p.set("show", "unusual");
    setParams(p, { replace: true });
  }

  function onSnooze(id: string) {
    snooze.mutate(id, { onSuccess: () => answerRef.current?.focus() });
  }

  // Nothing has ever arrived: Setup is the only useful page (same rule as Overview).
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;

  const all = open.data?.items ?? [];
  const hasGuard = all.some((i) => i.rule_id.startsWith("GUARD-"));
  const items = onlyGuard && hasGuard ? all.filter((i) => i.rule_id.startsWith("GUARD-")) : all;
  const shown = waiting(items, now);
  const later = items.filter((i) => !shown.includes(i));
  const item = (i: Insight, canSnooze: boolean) => (
    <li key={i.id}>
      <InsightItem
        insight={i}
        app={app}
        keep={keep()}
        now={now}
        onSnooze={canSnooze ? onSnooze : undefined}
        snoozing={snooze.isPending && snooze.variables === i.id}
        onIgnore={canSnooze && guardClient(i) ? (who) => ignore.mutate(who) : undefined}
        ignoring={ignore.isPending}
      />
    </li>
  );

  return (
    <>
      <ScreenTitle question={en.questions.attention} />
      <div className={styles.screen} aria-busy={open.isPending}>
        {open.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : open.isError ? (
          <ErrorState error={open.error} onRetry={() => void open.refetch()} />
        ) : (
          <>
            <div ref={answerRef} tabIndex={-1} className={styles.answer} aria-live="polite">
              <p className={styles.headline}>{shown.length ? t.answer.some(shown.length) : t.answer.none}</p>
              <p className={styles.detail}>
                {shown[0] ? t.answer.start(shown[0].title) : t.answer.noneDetail(app)}
                {!shown.length && later.length ? ` ${t.answer.snoozedDetail(later.length)}` : ""}
              </p>
            </div>
            <Link className={styles.alertsLink} to={`/apps/${encodeURIComponent(app)}/alerts${keep()}`}>
              {t.alertsLink}
            </Link>
            {snooze.isError ? (
              <p className={styles.problem} role="alert">
                {t.snoozeFailed}
              </p>
            ) : null}
            {ignore.isError ? (
              <p className={styles.problem} role="alert">
                {t.guard.failed}
              </p>
            ) : null}
            {hasGuard && tab === "open" ? (
              <div className={styles.filters}>
                <button
                  type="button"
                  className={styles.filter}
                  aria-pressed={onlyGuard}
                  aria-label={t.guard.filterLabel}
                  onClick={toggleGuard}
                >
                  {t.guard.filter}
                </button>
                {onlyGuard ? <span className={styles.note}>{t.guard.note}</span> : null}
              </div>
            ) : null}
            <Tabs
              label={t.tabs}
              keys={TABS}
              names={{ open: t.tab.open(shown.length), resolved: t.tab.resolved }}
              selected={tab}
              onSelect={select}
            >
              {tab === "open" ? (
                <>
                  {shown.length ? (
                    <ul className={styles.list}>{shown.map((i) => item(i, true))}</ul>
                  ) : (
                    <p className={styles.note}>{t.noneOpen}</p>
                  )}
                  {later.length ? (
                    <Disclosure summary={t.snoozedGroup(later.length)}>
                      <ul className={styles.list}>{later.map((i) => item(i, false))}</ul>
                    </Disclosure>
                  ) : null}
                </>
              ) : resolved.isPending ? (
                <span className="visually-hidden">{en.states.loading}</span>
              ) : resolved.isError ? (
                <ErrorState error={resolved.error} onRetry={() => void resolved.refetch()} />
              ) : resolved.data.items.length ? (
                <>
                  <p className={styles.note}>{t.resolvedNote}</p>
                  <ul className={styles.list}>{resolved.data.items.map((i) => item(i, false))}</ul>
                </>
              ) : (
                <EmptyState body={t.noneResolved} />
              )}
            </Tabs>
          </>
        )}
      </div>
    </>
  );
}
