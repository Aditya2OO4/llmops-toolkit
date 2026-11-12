import { Activity, Gauge, List, Network, Plug, Sparkles, TriangleAlert, Wrench } from "lucide-react";
import { en } from "../../copy/en";

export type NavKey = "overview" | "attention" | "requests" | "map" | "ai" | "quality" | "setup" | "advanced";

export interface NavItem {
  key: NavKey;
  label: string;
  icon: typeof Activity;
  /** Path for an app-scoped screen, or a fixed path. */
  path: (app: string | undefined) => string;
  end?: boolean;
}

const appPath = (suffix: string) => (app: string | undefined) =>
  app ? `/apps/${encodeURIComponent(app)}${suffix}` : "/";

export const NAV: NavItem[] = [
  { key: "overview", label: en.nav.overview, icon: Activity, path: appPath(""), end: true },
  { key: "attention", label: en.nav.attention, icon: TriangleAlert, path: appPath("/attention") },
  { key: "requests", label: en.nav.requests, icon: List, path: appPath("/requests") },
  { key: "map", label: en.nav.map, icon: Network, path: appPath("/map") },
  { key: "ai", label: en.nav.ai, icon: Sparkles, path: appPath("/ai") },
  { key: "quality", label: en.nav.quality, icon: Gauge, path: appPath("/quality") },
  { key: "setup", label: en.nav.setup, icon: Plug, path: () => "/setup" },
];

export const ADVANCED: NavItem = {
  key: "advanced",
  label: en.nav.advanced,
  icon: Wrench,
  path: () => "/advanced",
};

/** Phones: four tabs plus "More" (DESIGN_SYSTEM Section 4). */
export const TAB_KEYS: NavKey[] = ["overview", "attention", "requests", "ai"];
