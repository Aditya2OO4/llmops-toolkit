import { useId } from "react";
import type { AppItem } from "../../api/models";
import { en } from "../../copy/en";
import styles from "./AppSwitcher.module.css";

interface Props {
  apps: AppItem[];
  app: string;
  env: string | undefined;
  onApp: (app: string) => void;
  onEnv: (env: string) => void;
}

export function AppSwitcher({ apps, app, env, onApp, onEnv }: Props) {
  const appId = useId();
  const envId = useId();
  const current = apps.find((a) => a.app === app);
  const names = current ? apps.map((a) => a.app) : [app, ...apps.map((a) => a.app)];
  const envs = current?.envs ?? [];
  const activeEnv = env ?? current?.env;
  return (
    <div className={styles.switcher}>
      <div className={styles.field}>
        <label className={styles.caption} htmlFor={appId}>
          {en.shell.app}
        </label>
        <select id={appId} value={app} onChange={(e) => onApp(e.target.value)}>
          {names.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </div>
      {envs.length > 1 ? (
        <div className={styles.field}>
          <label className={styles.caption} htmlFor={envId}>
            {en.shell.environment}
          </label>
          <select id={envId} value={activeEnv} onChange={(e) => onEnv(e.target.value)}>
            {envs.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
      ) : activeEnv ? (
        <p className={styles.field}>
          <span className={styles.caption}>{en.shell.environment}</span>
          <span className={styles.value}>{activeEnv}</span>
        </p>
      ) : null}
    </div>
  );
}
