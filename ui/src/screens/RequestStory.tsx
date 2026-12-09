import { FileText, OctagonX, TriangleAlert } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { useStory } from "../api/hooks";
import { ApiError, type RequestStory as Story } from "../api/models";
import { Disclosure } from "../components/Disclosure/Disclosure";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { EmptyState, ErrorState } from "../components/States/States";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { duration, money, percent } from "../lib/format";
import { useViewQuery } from "../lib/url";
import styles from "./RequestStory.module.css";

type Step = Story["steps"][number];
type Log = Story["logs"][number];
type Line = { at: number; step: Step; depth: number } | { at: number; log: Log } | { at: number; end: number };

/** "0.0 s", "2.3 s": where in the request something happened (PRODUCT_UX 5.4). */
const at = (ms: number) => `${(ms / 1000).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s`;

/** The headline: how long, and how much of it was the AI (P1). */
export function storyText(s: Story): string[] {
  const t = en.story;
  // The request's own length: an online-eval judge can add spans to the trace after the response.
  const took = s.http && s.steps[0] ? s.steps[0].duration_ms : s.total_ms;
  const first = s.outcome === "failed" ? t.failedAfter(duration(took), s.http?.status ?? null) : t.took(duration(took));
  const h = s.headline;
  const model = [h.provider, h.model].filter(Boolean).join(", ");
  const second = h.ai_ms > 0 && model ? t.waited(duration(h.ai_ms), percent(h.ai_share), model) : t.noAi;
  return [first, second];
}

/** Steps (in tree order, with depth) and logs, merged by the moment they happened; then the response. */
export function timeline(s: Story): Line[] {
  const depth = new Map<string, number>();
  for (const step of s.steps) depth.set(step.span_id, step.parent_id ? (depth.get(step.parent_id) ?? -1) + 1 : 0);
  const lines: Line[] = s.steps.map((step) => ({ at: step.offset_ms, step, depth: depth.get(step.span_id) ?? 0 }));
  for (const log of s.logs) lines.push({ at: log.offset_ms, log });
  lines.sort((a, b) => a.at - b.at || Number("log" in a) - Number("log" in b)); // steps before logs at the same moment
  if (s.http?.status) lines.push({ at: s.total_ms, end: s.http.status });
  return lines;
}

export function RequestStory() {
  const { traceId = "" } = useParams();
  const { keep } = useViewQuery();
  const story = useStory(traceId);
  const t = en.story;
  return (
    <>
      <ScreenTitle question={en.questions.story} />
      <div className={styles.screen} aria-busy={story.isPending}>
        {story.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : story.isError ? (
          story.error instanceof ApiError && story.error.status === 404 ? (
            <EmptyState body={story.error.message} action={{ label: t.notFoundAction, to: "/" }} />
          ) : (
            <ErrorState error={story.error} onRetry={() => void story.refetch()} />
          )
        ) : (
          <StoryBody s={story.data} keep={keep()} />
        )}
      </div>
    </>
  );
}

function StoryBody({ s, keep }: { s: Story; keep: string }) {
  const t = en.story;
  const [first, second] = storyText(s);
  // The request itself always spans everything; the emphasis goes to the step inside it that took longest.
  const inner = s.steps.filter((st) => st.parent_id !== null);
  const widest = inner.length ? Math.max(...inner.map((st) => st.duration_ms)) : -1;
  const ai = s.ai;
  return (
    <>
      <Link className={styles.back} to={`/apps/${encodeURIComponent(s.app)}/requests${keep}`}>
        {t.back(s.app)}
      </Link>
      <div className={styles.answer}>
        <p className={styles.headline}>{first}</p>
        <p className={styles.lead}>{second}</p>
        {ai.calls ? (
          <p className={styles.detail}>
            {t.words(ai.input_tokens + ai.output_tokens, ai.input_tokens, ai.output_tokens, money(ai.cost_usd))}
          </p>
        ) : null}
      </div>
      <section aria-labelledby="steps-title" className={styles.steps}>
        <h2 id="steps-title" className={styles.title}>
          {t.steps}
        </h2>
        {s.logs.length ? <p className={styles.detail}>{t.logCount(s.logs.length)}</p> : null}
        <ol className={styles.timeline}>
          {timeline(s).map((line, i) => (
            <li key={i} className={"log" in line ? styles.logLine : styles.line} data-kind={"step" in line ? line.step.kind : "log" in line ? "log" : "end"}>
              <span className={styles.at}>{at(line.at)}</span>
              {"step" in line ? (
                <StepLine step={line.step} depth={line.depth} total={s.total_ms} widest={line.step.parent_id !== null && line.step.duration_ms === widest} app={s.app} keep={keep} />
              ) : "log" in line ? (
                <LogLine log={line.log} />
              ) : (
                <span className={styles.what}>
                  <span className={styles.label}>{t.sent}</span>
                  <span className={styles.sub}>{t.status(line.end)}</span>
                </span>
              )}
            </li>
          ))}
        </ol>
      </section>
      <Disclosure summary={t.details}>
        <dl className={styles.ids}>
          <dt>{en.details.traceId}</dt>
          <dd>{s.trace_id}</dd>
          <dt>{en.details.app}</dt>
          <dd>{s.app}</dd>
          <dt>{en.details.environment}</dt>
          <dd>{s.env}</dd>
        </dl>
        <p id="raw-title" className={styles.rawTitle}>
          {en.details.rawSpans(s.raw.spans.length)}
        </p>
        {/* scrollable, so it must be reachable from the keyboard */}
        <pre className={styles.raw} tabIndex={0} aria-labelledby="raw-title">
          {JSON.stringify(s.raw.spans, null, 2)}
        </pre>
      </Disclosure>
    </>
  );
}

/** The App map with this step opened; keeps the environment and range the person is looking at. */
function mapLink(app: string, stepId: string, keep: string): string {
  return `/apps/${encodeURIComponent(app)}/map${keep ? `${keep}&` : "?"}step=${stepId}`;
}

function StepLine({ step, depth, total, widest, app, keep }: { step: Step; depth: number; total: number; widest: boolean; app: string; keep: string }) {
  const left = total ? (step.offset_ms / total) * 100 : 0;
  const width = total ? Math.max((step.duration_ms / total) * 100, 0.5) : 0;
  return (
    <>
      <span className={styles.what} style={{ paddingInlineStart: `calc(${Math.min(depth, 4)} * var(--s4))` }}>
        <span className={styles.label}>
          {step.status === "error" ? (
            <span className={styles.failed}>
              <OctagonX aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
              {en.story.failedStep}
            </span>
          ) : null}
          {step.label}
        </span>
        {step.detail ? <span className={styles.sub}>{step.detail}</span> : null}
        {step.step_id ? (
          <Link className={styles.onMap} to={mapLink(app, step.step_id, keep)} aria-label={en.story.onMapFor(step.label)}>
            {en.story.onMap}
          </Link>
        ) : null}
      </span>
      <span className={styles.took}>{duration(step.duration_ms)}</span>
      <span className={styles.track} aria-hidden="true">
        <span className={widest ? `${styles.bar} ${styles.widest}` : styles.bar} style={{ left: `${left}%`, width: `${width}%` }} />
      </span>
    </>
  );
}

function LogLine({ log }: { log: Log }) {
  const level = log.level.toUpperCase();
  const Icon = level === "ERROR" || level === "CRITICAL" ? OctagonX : level === "WARNING" ? TriangleAlert : FileText;
  const tone = level === "ERROR" || level === "CRITICAL" ? styles.bad : level === "WARNING" ? styles.warn : "";
  return (
    <span className={styles.what}>
      <span className={`${styles.logWord} ${tone}`}>
        <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
        {en.story.log}
      </span>
      <span className={styles.message}>{log.message}</span>
    </span>
  );
}
