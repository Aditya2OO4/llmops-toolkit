import { MoreHorizontal, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Link,
  matchPath,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
  useNavigationType,
} from "react-router-dom";
import { isMock } from "../../api";
import { useApps, useInsights, waiting } from "../../api/hooks";
import { en } from "../../copy/en";
import { useViewQuery } from "../../lib/url";
import { AppSwitcher } from "../AppSwitcher/AppSwitcher";
import { RangeSwitcher } from "../RangeSwitcher/RangeSwitcher";
import { ScenarioMenu } from "../ScenarioMenu/ScenarioMenu";
import { SignOut } from "../SignOut/SignOut";
import { ThemeToggle } from "../ThemeToggle/ThemeToggle";
import styles from "./AppShell.module.css";
import { useGoShortcuts } from "../../lib/shortcuts";
import { focusScreenTitle } from "../ScreenTitle/ScreenTitle";
import { ADVANCED, NAV, TAB_KEYS, type NavItem } from "./nav";

export function AppShell() {
  const { pathname, hash } = useLocation();
  const navigate = useNavigate();
  const navigationType = useNavigationType();
  const { range, env, setRange, keep } = useViewQuery();
  const routeApp = matchPath("/apps/:app/*", pathname)?.params.app;
  const apps = useApps();
  const app = routeApp ?? apps.data?.items[0]?.app;
  const open = useInsights(routeApp, env, "open");
  const attention = waiting(open.data?.items).length;
  // The small-screen "More" menu belongs to the page it was opened on: navigating closes it.
  const here = pathname + hash;
  const [moreOpenAt, setMoreOpenAt] = useState<string | null>(null);
  const moreOpen = moreOpenAt === here;
  // One pill glides to whichever link is current (instead of each link painting its own background).
  const railRef = useRef<HTMLElement>(null);
  const [pill, setPill] = useState<{ top: number; height: number } | null>(null);
  const [glide, setGlide] = useState(false);
  // Quality compares prompt versions, not a time range; Setup and Advanced have no app topbar.
  const timeless = Boolean(matchPath("/apps/:app/quality", pathname));
  useGoShortcuts(app, (suffix) => navigate(`/apps/${encodeURIComponent(app ?? "")}${suffix}${keep()}`));

  // Focus the screen title after the person navigates, so keyboard and screen-reader users land on
  // the answer. Not on first load and not on redirects (REPLACE): nothing was chosen there.
  // A link to one item (#id) lets the screen focus that item instead.
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    if (navigationType === "REPLACE" || hash) return;
    focusScreenTitle();
  }, [pathname, hash, navigationType]);

  useLayoutEffect(() => {
    const place = () => {
      const current = railRef.current?.querySelector<HTMLElement>('a[aria-current="page"]');
      setPill(current ? { top: current.offsetTop, height: current.offsetHeight } : null);
    };
    place();
    void document.fonts?.ready.then(place);
    // the first placement jumps; only later moves glide
    const frame = requestAnimationFrame(() => setGlide(true));
    return () => cancelAnimationFrame(frame);
  }, [pathname, attention]);

  useEffect(() => {
    if (!moreOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMoreOpenAt(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [moreOpen]);

  const link = (item: NavItem, compact = false) => {
    const Icon = item.icon;
    const label = compact && item.key === "attention" ? en.nav.attentionShort : item.label;
    const to = `${item.path(app)}${item.path(app).startsWith("/apps/") ? keep() : ""}`;
    if (to === "/") {
      // No app known yet (fresh install or server unreachable): a plain link, never "current".
      return (
        <Link key={item.key} to={to} className={compact ? styles.tab : styles.navLink}>
          <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
          <span>{label}</span>
        </Link>
      );
    }
    return (
      <NavLink key={item.key} to={to} end={item.end} className={compact ? styles.tab : styles.navLink}>
        <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
        <span>{label}</span>
        {item.key === "attention" && attention > 0 ? (
          <>
            <span className={styles.count} aria-hidden="true">
              {attention}
            </span>
            <span className="visually-hidden">{en.shell.attentionBadge(attention)}</span>
          </>
        ) : null}
      </NavLink>
    );
  };

  const tabs = NAV.filter((n) => TAB_KEYS.includes(n.key));
  const rest = [...NAV.filter((n) => !TAB_KEYS.includes(n.key)), ADVANCED];

  return (
    <div className={styles.shell}>
      <a className="skip-link" href="#main">
        {en.shell.skip}
      </a>
      <nav className={styles.rail} aria-label={en.shell.nav} ref={railRef}>
        {pill ? (
          <span
            className={`${styles.pill} ${glide ? styles.glide : ""}`}
            style={{ transform: `translateY(${pill.top}px)`, height: pill.height }}
            aria-hidden="true"
          />
        ) : null}
        <p className={styles.brand}>
          <svg className={styles.mark} viewBox="0 0 24 24" aria-hidden="true">
            <rect x="2" y="9" width="4" height="9" rx="1.5" fill="currentColor" opacity="0.45" />
            <rect x="10" y="3" width="4" height="18" rx="1.5" fill="currentColor" />
            <rect x="18" y="7" width="4" height="11" rx="1.5" fill="currentColor" opacity="0.7" />
          </svg>
          {en.product}
        </p>
        {NAV.map((item) => link(item))}
        <div className={styles.railFoot}>
          {link(ADVANCED)}
          <ThemeToggle />
          <SignOut />
        </div>
      </nav>

      <div className={styles.column}>
        {routeApp ? (
          <header className={styles.topbar}>
            <AppSwitcher
              apps={apps.data?.items ?? []}
              app={routeApp}
              env={env}
              onApp={(next) => navigate(`/apps/${encodeURIComponent(next)}${keep({ env: undefined })}`)}
              onEnv={(next) => navigate(`${pathname}${keep({ env: next })}`)}
            />
            {timeless ? null : (
              <div className={styles.range}>
                <RangeSwitcher value={range} onChange={setRange} />
              </div>
            )}
          </header>
        ) : null}
        <main id="main" className={styles.main}>
          <Outlet />
        </main>
      </div>

      <nav className={styles.tabbar} aria-label={en.shell.nav}>
        {tabs.map((item) => link(item, true))}
        <button
          type="button"
          className={styles.tab}
          aria-expanded={moreOpen}
          aria-controls="more-menu"
          onClick={() => setMoreOpenAt(moreOpen ? null : here)}
        >
          {moreOpen ? (
            <X aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
          ) : (
            <MoreHorizontal aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
          )}
          <span>{moreOpen ? en.shell.moreClose : en.shell.more}</span>
        </button>
      </nav>
      {moreOpen ? (
        <div id="more-menu" className={styles.more}>
          {rest.map((item) => link(item))}
          <ThemeToggle />
          <SignOut />
        </div>
      ) : null}
      {isMock ? <ScenarioMenu /> : null}
    </div>
  );
}
