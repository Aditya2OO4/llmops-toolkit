import { useId, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { useAlertLog, useAlerts, useSaveAlerts, useTestAlerts } from "../api/hooks";
import type { AlertSettings, AlertSettingsIn } from "../api/models";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { ErrorState } from "../components/States/States";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { useViewQuery } from "../lib/url";
import styles from "./Alerts.module.css";

const t = en.alerts;
const HOURS = Array.from({ length: 24 }, (_, h) => h);
// Whole and half hours from UTC-12 to UTC+14, in minutes.
const OFFSETS = Array.from({ length: 53 }, (_, i) => -720 + i * 30);

/** "+5:30", "-8:00": how far the owner's clock is from UTC. */
export function offsetLabel(minutes: number): string {
  const sign = minutes < 0 ? "-" : "+";
  const abs = Math.abs(minutes);
  return `${sign}${Math.floor(abs / 60)}:${String(abs % 60).padStart(2, "0")}`;
}

interface Form {
  enabled: boolean;
  scope: "guard" | "all";
  webhookUrl: string;
  webhookSecret: string;
  emails: string;
  quietEnabled: boolean;
  quietStart: number;
  quietEnd: number;
  quietAllowAction: boolean;
  offset: number;
  digestHour: number;
}

function fromServer(s: AlertSettings): Form {
  // Never saved before: start from the browser's own time zone so quiet hours mean "my" night.
  const offset = s.updated_at === null ? -new Date().getTimezoneOffset() : s.utc_offset_min;
  return {
    enabled: s.enabled,
    scope: s.scope,
    webhookUrl: "",
    webhookSecret: "",
    emails: s.emails.join(", "),
    quietEnabled: s.quiet_enabled,
    quietStart: s.quiet_start,
    quietEnd: s.quiet_end,
    quietAllowAction: s.quiet_allow_action,
    offset: Math.round(offset / 30) * 30,
    digestHour: s.digest_hour,
  };
}

/** Empty URL / secret boxes mean "keep what is saved" (null); removing is its own button. */
export function toRequest(f: Form, clearWebhook = false): AlertSettingsIn {
  return {
    enabled: f.enabled,
    scope: f.scope,
    webhook_url: clearWebhook ? "" : f.webhookUrl.trim() || null,
    webhook_secret: clearWebhook ? "" : f.webhookSecret || null,
    emails: f.emails
      .split(",")
      .map((e) => e.trim())
      .filter(Boolean),
    quiet_enabled: f.quietEnabled,
    quiet_start: f.quietStart,
    quiet_end: f.quietEnd,
    quiet_allow_action: f.quietAllowAction,
    utc_offset_min: f.offset,
    digest_hour: f.digestHour,
  };
}

function answer(s: AlertSettings): string {
  if (!s.enabled) return t.answer.off;
  return s.webhook_set || s.emails.length ? t.answer.on : t.answer.noWay;
}

/** "Will I hear about it when something is unusual?" (docs/GUARD.md Section 7, G3). */
export function Alerts() {
  const { app = "" } = useParams();
  const { env, keep } = useViewQuery();
  const settings = useAlerts(app, env);
  return (
    <>
      <ScreenTitle question={en.questions.alerts} />
      <div className={styles.screen} aria-busy={settings.isPending}>
        {settings.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : settings.isError ? (
          <ErrorState error={settings.error} onRetry={() => void settings.refetch()} />
        ) : (
          <Body app={app} env={env} settings={settings.data} />
        )}
        <Link className={styles.link} to={`/apps/${encodeURIComponent(app)}/attention${keep()}`}>
          {t.back}
        </Link>
      </div>
    </>
  );
}

function Body({ app, env, settings }: { app: string; env: string | undefined; settings: AlertSettings }) {
  const id = useId();
  const [form, setForm] = useState<Form>(() => fromServer(settings));
  const save = useSaveAlerts(app, env);
  const test = useTestAlerts(app, env);
  const log = useAlertLog(app, env);
  // New settings from the server (after a save or a refetch) reset the form, during render.
  const [loaded, setLoaded] = useState(settings);
  if (loaded !== settings) {
    setLoaded(settings);
    setForm(fromServer(settings));
  }
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm((f) => ({ ...f, [key]: value }));

  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate(toRequest(form));
  }

  const hours = (value: number, onChange: (h: number) => void, name: string) => (
    <select id={`${id}-${name}`} value={value} onChange={(e) => onChange(Number(e.target.value))}>
      {HOURS.map((h) => (
        <option key={h} value={h}>
          {t.hour(h)}
        </option>
      ))}
    </select>
  );

  return (
    <>
      <div aria-live="polite">
        <p className={styles.headline}>{answer(settings)}</p>
        {settings.enabled ? <p className={styles.detail}>{t.answer.onDetail}</p> : null}
      </div>
      <form className={styles.form} onSubmit={submit}>
        <label className={styles.check}>
          <input type="checkbox" checked={form.enabled} onChange={(e) => set("enabled", e.target.checked)} />
          <span>{t.turnOn}</span>
        </label>
        <p className={styles.help}>{t.turnOnHelp}</p>

        <fieldset className={styles.group}>
          <legend>{t.what.title}</legend>
          {(["guard", "all"] as const).map((scope) => (
            <label key={scope} className={styles.check}>
              <input type="radio" name={`${id}-scope`} checked={form.scope === scope} onChange={() => set("scope", scope)} />
              <span>{t.what[scope]}</span>
            </label>
          ))}
        </fieldset>

        <fieldset className={styles.group}>
          <legend>{t.where.title}</legend>
          <div className={styles.field}>
            <label htmlFor={`${id}-url`}>{t.webhook.title}</label>
            <input
              id={`${id}-url`}
              type="url"
              inputMode="url"
              autoComplete="off"
              placeholder={t.webhook.placeholder}
              value={form.webhookUrl}
              onChange={(e) => set("webhookUrl", e.target.value)}
            />
            <span className={styles.help}>{settings.webhook_set ? t.webhook.saved(settings.webhook_hint) : t.webhook.help}</span>
          </div>
          <div className={styles.field}>
            <label htmlFor={`${id}-secret`}>{t.webhook.secret}</label>
            <input
              id={`${id}-secret`}
              type="password"
              autoComplete="new-password"
              value={form.webhookSecret}
              onChange={(e) => set("webhookSecret", e.target.value)}
            />
            <span className={styles.help}>{settings.webhook_secret_set ? t.webhook.secretSaved : t.webhook.secretHelp}</span>
          </div>
          {settings.webhook_set ? (
            <div className={styles.actions}>
              <button type="button" className={styles.button} onClick={() => save.mutate(toRequest(form, true))}>
                {t.webhook.remove}
              </button>
            </div>
          ) : null}
          <div className={styles.field}>
            <label htmlFor={`${id}-email`}>{t.email.title}</label>
            <input
              id={`${id}-email`}
              type="text"
              inputMode="email"
              autoComplete="off"
              placeholder={t.email.placeholder}
              value={form.emails}
              onChange={(e) => set("emails", e.target.value)}
            />
            <span className={styles.help}>{settings.email_available ? t.email.help : t.email.unavailable}</span>
          </div>
        </fieldset>

        <fieldset className={styles.group}>
          <legend>{t.quiet.title}</legend>
          <label className={styles.check}>
            <input type="checkbox" checked={form.quietEnabled} onChange={(e) => set("quietEnabled", e.target.checked)} />
            <span>{t.quiet.turnOn}</span>
          </label>
          <div className={styles.row}>
            <div className={styles.field}>
              <label htmlFor={`${id}-from`}>{t.quiet.from}</label>
              {hours(form.quietStart, (h) => set("quietStart", h), "from")}
            </div>
            <div className={styles.field}>
              <label htmlFor={`${id}-to`}>{t.quiet.to}</label>
              {hours(form.quietEnd, (h) => set("quietEnd", h), "to")}
            </div>
          </div>
          <label className={styles.check}>
            <input type="checkbox" checked={form.quietAllowAction} onChange={(e) => set("quietAllowAction", e.target.checked)} />
            <span>{t.quiet.urgent}</span>
          </label>
          <p className={styles.help}>{t.quiet.help}</p>
        </fieldset>

        <fieldset className={styles.group}>
          <legend>{t.digest.title}</legend>
          <div className={styles.row}>
            <div className={styles.field}>
              <label htmlFor={`${id}-digest`}>{t.digest.at}</label>
              {hours(form.digestHour, (h) => set("digestHour", h), "digest")}
            </div>
            <div className={styles.field}>
              <label htmlFor={`${id}-zone`}>{t.zone.title}</label>
              <select id={`${id}-zone`} value={form.offset} onChange={(e) => set("offset", Number(e.target.value))}>
                {OFFSETS.map((m) => (
                  <option key={m} value={m}>
                    {t.zone.offset(offsetLabel(m))}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <p className={styles.help}>{t.digest.help}</p>
        </fieldset>

        <div className={styles.actions}>
          <button type="submit" className={`${styles.button} ${styles.primary}`} disabled={save.isPending}>
            {save.isPending ? t.saving : t.save}
          </button>
          <button type="button" className={styles.button} disabled={test.isPending} onClick={() => test.mutate()}>
            {test.isPending ? t.testing : t.test}
          </button>
        </div>
        <div aria-live="polite">
          {save.isSuccess ? <p className={styles.good}>{t.saved}</p> : null}
          {save.isError ? <p className={styles.bad} role="alert">{save.error.message || t.saveFailed}</p> : null}
          {test.isError ? <p className={styles.bad} role="alert">{t.testNone}</p> : null}
          {test.data?.results.map((r) =>
            r.ok ? (
              <p key={r.channel} className={styles.good}>
                {t.testOk(t.channel[r.channel])}
              </p>
            ) : (
              <p key={r.channel} className={styles.bad}>
                {t.testFailed(t.channel[r.channel], r.error)}
              </p>
            ),
          )}
        </div>
      </form>

      <section aria-labelledby={`${id}-log`} className={styles.group}>
        <h2 id={`${id}-log`} className={styles.headline}>
          {t.log.title}
        </h2>
        {log.data && log.data.items.length ? (
          <ul className={styles.log}>
            {log.data.items.map((item, i) => (
              <li key={`${item.ts}-${item.channel}-${i}`}>
                <span className={styles.when}>{new Date(item.ts * 1000).toLocaleString()}</span>
                <span>{item.title}</span>
                <span className={styles.muted}>{t.log.kind[item.kind]}</span>
                <span className={item.ok ? styles.good : styles.bad}>{item.ok ? t.log.ok : `${t.log.failed}. ${item.error}`}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className={styles.muted}>{t.log.none}</p>
        )}
      </section>
      <p className={styles.help}>{t.note}</p>
    </>
  );
}
