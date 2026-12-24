import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from ".";
import type { AlertSettingsIn, Insight, InsightStatus, Range, RequestTab, SeriesMetric } from "./models";

const LIVE_MS = 5000; // Overview and Needs attention refresh every 5 s (docs/UI_ARCHITECTURE.md)

export function useApps() {
  return useQuery({ queryKey: ["apps"], queryFn: () => api.apps(), refetchInterval: LIVE_MS });
}

export function useSummary(app: string | undefined, env: string | undefined, range: Range) {
  return useQuery({
    queryKey: ["summary", app, env, range],
    queryFn: () => api.summary(app as string, { env, range }),
    enabled: Boolean(app),
    refetchInterval: LIVE_MS,
    placeholderData: keepPreviousData, // refresh in place; never blank the screen
  });
}

export function useInsights(app: string | undefined, env: string | undefined, status: InsightStatus) {
  return useQuery({
    queryKey: ["insights", app, env, status],
    queryFn: () => api.insights(app as string, { env, status }),
    enabled: Boolean(app),
    refetchInterval: LIVE_MS,
    placeholderData: keepPreviousData,
  });
}

/** Open findings that are not snoozed: the nav badge and the verdict count. */
export function waiting(items: Insight[] | undefined, now = Date.now() / 1000): Insight[] {
  return (items ?? []).filter((i) => i.status === "open" && !(i.snoozed_until && i.snoozed_until > now));
}

/** Snooze for 24 hours, then refresh everything that shows findings. */
export function useSnooze(app: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.snooze(app, id),
    onSettled: async () => {
      await Promise.all(
        [["insights", app], ["summary", app], ["apps"]].map((queryKey) => client.invalidateQueries({ queryKey })),
      );
    },
  });
}

/** Guard: "Ignore this client" / "Mark as expected", then refresh everything that shows findings. */
export function useIgnoreClient(app: string, env?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (who: { client: string; route?: string }) => api.ignoreClient(app, { env, ...who }),
    onSettled: async () => {
      await Promise.all(
        [["insights", app], ["summary", app], ["apps"]].map((queryKey) => client.invalidateQueries({ queryKey })),
      );
    },
  });
}

/** Guard alerts (G3). Settings are read on demand and never polled while the person is typing. */
export function useAlerts(app: string, env?: string) {
  return useQuery({ queryKey: ["alerts", app, env], queryFn: () => api.alerts(app, { env }) });
}

export function useAlertLog(app: string, env?: string) {
  return useQuery({ queryKey: ["alert-log", app, env], queryFn: () => api.alertLog(app, { env }) });
}

export function useSaveAlerts(app: string, env?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AlertSettingsIn) => api.saveAlerts(app, { env }, body),
    onSuccess: (saved) => client.setQueryData(["alerts", app, env], saved),
  });
}

export function useTestAlerts(app: string, env?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api.testAlerts(app, { env }),
    onSettled: () => client.invalidateQueries({ queryKey: ["alert-log", app, env] }),
  });
}

export function useRequests(
  app: string | undefined,
  query: { env?: string; range: Range; tab: RequestTab; route?: string; limit: number },
) {
  return useQuery({
    queryKey: ["requests", app, query],
    queryFn: () => api.requests(app as string, query),
    enabled: Boolean(app),
    refetchInterval: LIVE_MS,
    placeholderData: keepPreviousData,
  });
}

export function useAi(app: string | undefined, env: string | undefined, range: Range) {
  return useQuery({
    queryKey: ["ai", app, env, range],
    queryFn: () => api.ai(app as string, { env, range }),
    enabled: Boolean(app),
    refetchInterval: LIVE_MS,
    placeholderData: keepPreviousData,
  });
}

const MAP_MS = 15_000; // the server marks the map cacheable for 15 s

export function useAppMap(app: string | undefined, env: string | undefined, range: Range) {
  return useQuery({
    queryKey: ["map", app, env, range],
    queryFn: () => api.appMap(app as string, { env, range }),
    enabled: Boolean(app),
    refetchInterval: MAP_MS,
    placeholderData: keepPreviousData,
  });
}

const CODE_MAP_MS = 60_000; // the code changes rarely; the numbers on it follow the map

/** Only fetched while "All code" is open: the server reads the code (cached for 30 s). */
export function useCodeMap(app: string | undefined, env: string | undefined, range: Range, enabled: boolean) {
  return useQuery({
    queryKey: ["code-map", app, env, range],
    queryFn: () => api.codeMap(app as string, { env, range }),
    enabled: Boolean(app) && enabled,
    refetchInterval: CODE_MAP_MS,
    placeholderData: keepPreviousData,
  });
}

const SERIES_MS = 15_000; // the server marks series cacheable for 15 s

export function useSeries(app: string | undefined, env: string | undefined, range: Range, metric: SeriesMetric) {
  return useQuery({
    queryKey: ["series", app, env, range, metric],
    queryFn: () => api.series(app as string, { env, range, metric }),
    enabled: Boolean(app),
    refetchInterval: SERIES_MS,
    placeholderData: keepPreviousData,
  });
}

const QUALITY_MS = 30_000; // eval runs are minutes apart; no need to poll like Overview

export function useQualityVersions(app: string | undefined) {
  return useQuery({
    queryKey: ["quality-versions", app],
    queryFn: () => api.qualityVersions(app as string),
    enabled: Boolean(app),
    refetchInterval: QUALITY_MS,
    placeholderData: keepPreviousData,
  });
}

/** Before (a) and after (b); undefined lets the server pick the newest two. */
export function useCompare(app: string | undefined, a: string | undefined, b: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["quality-compare", app, a, b],
    queryFn: () => api.compare(app as string, { a, b }),
    enabled: Boolean(app) && enabled,
    refetchInterval: QUALITY_MS,
    placeholderData: keepPreviousData,
  });
}

/** A finished request never changes: fetched once, kept while the person reads it. */
export function useStory(traceId: string | undefined) {
  return useQuery({
    queryKey: ["story", traceId],
    queryFn: () => api.story(traceId as string),
    enabled: Boolean(traceId),
    staleTime: Infinity,
  });
}

/** Component health on the Advanced page; the server caches it for 10 s. */
export function useAdvanced() {
  return useQuery({ queryKey: ["advanced"], queryFn: () => api.advanced(), refetchInterval: 15_000 });
}

/** Does this server have a password, and is this browser signed in? Changes only on sign-in/out. */
export function useAuthStatus() {
  return useQuery({ queryKey: ["auth"], queryFn: () => api.authStatus(), staleTime: Infinity });
}

const SETUP_MS = 2000; // Setup watches for the first event every 2 s (docs/PRODUCT_UX.md Section 6)

export function useSetupStatus() {
  return useQuery({
    queryKey: ["setup"],
    queryFn: () => api.setupStatus(),
    refetchInterval: SETUP_MS,
    placeholderData: keepPreviousData,
  });
}
