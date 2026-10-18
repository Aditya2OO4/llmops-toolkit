import { currentScenario } from "../../api/mockClient";
import { en } from "../../copy/en";
import { SCENARIO_NAMES } from "../../mocks/scenarios";
import styles from "./ScenarioMenu.module.css";

/** Mock builds only: switch between the fixture scenarios (the Pages demo uses this). */
export function ScenarioMenu() {
  if (typeof navigator !== "undefined" && navigator.webdriver) return null; // keep screenshots clean
  const current = currentScenario();
  return (
    <aside className={styles.menu} aria-label={en.demo.label}>
      <label className={styles.field}>
        <span className={styles.caption}>{en.demo.label}</span>
        <select
          value={current}
          onChange={(e) => {
            const url = new URL(window.location.href);
            url.searchParams.set("scenario", e.target.value);
            url.pathname = import.meta.env.BASE_URL;
            window.location.assign(url.toString());
          }}
        >
          {SCENARIO_NAMES.map((name) => (
            <option key={name} value={name}>
              {en.demo.scenarios[name]}
            </option>
          ))}
        </select>
      </label>
      <p className={styles.note}>{en.demo.note}</p>
    </aside>
  );
}
