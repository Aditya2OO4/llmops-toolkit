import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from ".";
import type { Insight, InsightStatus, Range, RequestTab } from "./models";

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

/** A finished request never changes: fetched once, kept while the person reads it. */
export function useStory(traceId: string | undefined) {
  return useQuery({
    queryKey: ["story", traceId],
    queryFn: () => api.story(traceId as string),
    enabled: Boolean(traceId),
    staleTime: Infinity,
  });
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
