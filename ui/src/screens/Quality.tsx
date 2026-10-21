import { Minus, TrendingDown, TrendingUp } from "lucide-react";
import { useId } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { useApps, useCompare, useQualityVersions } from "../api/hooks";
import type { CheckCompare, QualityCompare, QualityVersion, WorseCase } from "../api/models";
import { Disclosure } from "../components/Disclosure/Disclosure";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { EmptyState, ErrorState } from "../components/States/States";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { QUALITY_DOCS } from "../lib/links";
import { useViewQuery } from "../lib/url";
import styles from "./Quality.module.css";

const t = en.quality;

/** 87 -> "87", 75.3 -> "75.3" (scores are 0-100 with at most one decimal). */
export const score = (n: number) => n.toLocaleString("en-US", { maximumFractionDigits: 1 });
const signed = (n: number) => (n > 0 ? `+${score(n)}` : n < 0 ? `−${score(-n)}` : "0");

/** The one-sentence answer, its biggest mover and what was compared (P2, P5). */
export function answerText(c: QualityCompare): [string, string, string] {
  const [a, b] = [c.a.version, c.b.version];
  const basis = (s: QualityCompare["a"]) => `${s.version}, ${t.answer.basis(t.kind[s.kind].toLowerCase(), s.cases)}`;
  const detail = t.answer.compared(basis(c.a), basis(c.b));
  if (c.checks.length === 0) return [t.answer.same(b, a), t.answer.noChecks, detail];
  const worse = c.checks.filter((x) => x.verdict === "worse");
  const better = c.checks.filter((x) => x.verdict === "better");
  const moved = worse.length ? worse : better;
  if (moved.length === 0) return [t.answer.same(b, a), t.answer.allSame(c.checks.length), detail];
  // The biggest mover in the direction of the verdict; worse wins over better (it is the one to act on).
  const top = [...moved].sort((x, y) => Math.abs(y.change) - Math.abs(x.change))[0] as CheckCompare;
  const headline = worse.length ? t.answer.worse(b, a) : t.answer.better(b, a);
  const sameCount = c.checks.filter((x) => x.verdict === "same").length;
  const lead =
    t.answer.moved(top.label, score(top.a), score(top.b), top.change > 0, score(Math.abs(top.change))) +
    (moved.length === 1 ? t.answer.rest(sameCount) : "");
  return [headline, lead, detail];
}

/** "Did my last change make answers better or worse?" - two prompt versions side by side, check by
 * check, and the test cases that got worse (PRODUCT_UX 5.6). */
export function Quality() {
  const { app = "" } = useParams();
  const { keep } = useViewQuery();
  const [params, setParams] = useSearchParams();
  const a = params.get("a") ?? undefined;
  const b = params.get("b") ?? undefined;
  const versions = useQualityVersions(app);
  const items = versions.data?.items ?? [];
  const same = a !== undefined && a === b;
  const compare = useCompare(app, a, b, items.length >= 2 && !same);
  const apps = useApps();
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;

  function pick(side: "a" | "b", version: string) {
    const p = new URLSearchParams(params);
    p.set(side, version);
    // The other side keeps what is on screen, so changing one picker never moves the other.
    const other = side === "a" ? "b" : "a";
    const shown = compare.data?.[other].version;
    if (!p.get(other) && shown) p.set(other, shown);
    setParams(p);
  }

  let body;
  if (versions.isPending) body = <Loading />;
  else if (versions.isError) body = <ErrorState error={versions.error} onRetry={() => void versions.refetch()} />;
  else if (items.length === 0)
    body = (
      <>
        <p className={styles.headline}>{t.none}</p>
        <EmptyState body={t.noneBody} action={{ label: t.setUp, to: QUALITY_DOCS }} />
      </>
    );
  else if (items.length === 1) {
    const only = items[0] as QualityVersion;
    body = (
      <>
        <p className={styles.headline}>{t.one(only.version, score(only.score))}</p>
        <EmptyState body={t.oneBody} />
      </>
    );
  } else {
    const shownA = compare.data?.a.version ?? a ?? "";
    const shownB = compare.data?.b.version ?? b ?? "";
    body = (
      <>
        <Pickers items={items} a={shownA} b={shownB} onPick={pick} />
        {same ? (
          <EmptyState body={t.pickSame} />
        ) : compare.isPending ? (
          <Loading />
        ) : compare.isError ? (
          <ErrorState error={compare.error} onRetry={() => void compare.refetch()} />
        ) : (
          <Comparison c={compare.data} keep={keep()} />
        )}
      </>
    );
  }

  return (
    <>
      <ScreenTitle question={en.questions.quality} />
      <div className={styles.screen} aria-busy={versions.isPending || compare.isFetching}>
        {body}
      </div>
    </>
  );
}

function Loading() {
  return (
    <>
      <VerdictSkeleton />
      <span className="visually-hidden">{en.states.loading}</span>
    </>
  );
}

function Pickers(props: {
  items: QualityVersion[];
  a: string;
  b: string;
  onPick: (side: "a" | "b", v: string) => void;
}) {
  const id = useId();
  const field = (side: "a" | "b", label: string) => (
    <div className={styles.field}>
      <label htmlFor={`${id}-${side}`} className={styles.caption}>
        {label}
      </label>
      <select id={`${id}-${side}`} value={props[side]} onChange={(e) => props.onPick(side, e.target.value)}>
        {props.items.map((v) => (
          <option key={v.version} value={v.version}>
            {t.picker.option(v.version, t.kind[v.kind].toLowerCase(), score(v.score))}
          </option>
        ))}
      </select>
    </div>
  );
  return (
    <div className={styles.pickers}>
      {field("a", t.picker.before)}
      {field("b", t.picker.after)}
    </div>
  );
}

const VERDICT = {
  better: { icon: TrendingUp, tone: "good" },
  same: { icon: Minus, tone: "muted" },
  worse: { icon: TrendingDown, tone: "bad" },
} as const;
const ORDER = { worse: 0, better: 1, same: 2 } as const;

function Comparison({ c, keep }: { c: QualityCompare; keep: string }) {
  const labels = new Map(c.checks.map((x) => [x.evaluator, x.label]));
  const live = c.a.kind === "live_sample" || c.b.kind === "live_sample";
  return (
    <>
      <div className={styles.answer} aria-live="polite">
        {answerText(c).map((line, i) => (
          <p key={i} className={[styles.headline, styles.lead, styles.muted][i]}>
            {line}
          </p>
        ))}
      </div>
      {c.checks.length ? <Checks c={c} /> : null}
      <section aria-labelledby="cases-title" className={styles.section}>
        <h2 id="cases-title" className={styles.title}>
          {t.cases.title(c.worse_cases.length)}
        </h2>
        {c.worse_cases.length === 0 ? (
          <p className={styles.muted}>{live ? t.cases.live : t.cases.none}</p>
        ) : (
          <ul className={styles.cases}>
            {c.worse_cases.map((w) => (
              <li key={`${w.case_id}/${w.evaluator}`}>
                <Case w={w} label={labels.get(w.evaluator) ?? w.evaluator} keep={keep} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function Checks({ c }: { c: QualityCompare }) {
  const cols = t.checks.columns;
  return (
    <section aria-labelledby="checks-title" className={styles.section}>
      <h2 id="checks-title" className={styles.title}>
        {t.checks.title}
      </h2>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">{cols.check}</th>
            <th scope="col" className={styles.num}>
              {cols.before} <span className={styles.version}>{c.a.version}</span>
            </th>
            <th scope="col" className={styles.num}>
              {cols.after} <span className={styles.version}>{c.b.version}</span>
            </th>
            <th scope="col" className={styles.num}>
              {cols.change}
            </th>
            <th scope="col">{cols.result}</th>
          </tr>
        </thead>
        <tbody>
          {/* Worse first, then Better, then Same; the biggest change first within each. */}
          {[...c.checks]
            .sort(
              (x, y) =>
                ORDER[x.verdict] - ORDER[y.verdict] ||
                Math.abs(y.change) - Math.abs(x.change) ||
                x.label.localeCompare(y.label),
            )
            .map((x) => {
              const { icon: Icon, tone } = VERDICT[x.verdict];
              return (
                <tr key={x.evaluator} data-verdict={x.verdict}>
                  <th scope="row">{x.label}</th>
                  <td className={styles.num}>{score(x.a)}</td>
                  <td className={styles.num}>{score(x.b)}</td>
                  <td className={styles.num}>{signed(x.change)}</td>
                  <td>
                    <span className={`${styles.verdict} ${styles[tone]}`}>
                      <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
                      {t.checks.verdict[x.verdict]}
                    </span>
                  </td>
                </tr>
              );
            })}
        </tbody>
      </table>
      <p className={styles.muted}>{t.checks.outOf}</p>
    </section>
  );
}

function Case({ w, label, keep }: { w: WorseCase; label: string; keep: string }) {
  return (
    <Disclosure summary={t.cases.row(w.case_id, label, score(w.a), score(w.b))}>
      {w.input !== null ? (
        <dl className={styles.content}>
          <dt>{t.cases.question}</dt>
          <dd>{w.input}</dd>
          <dt>{t.cases.answer}</dt>
          <dd>{w.output ?? ""}</dd>
        </dl>
      ) : (
        <p className={styles.muted}>{t.cases.noContent}</p>
      )}
      {w.trace_id ? (
        <Link className={styles.open} to={`/requests/${w.trace_id}${keep}`}>
          {t.cases.open}
        </Link>
      ) : null}
    </Disclosure>
  );
}
