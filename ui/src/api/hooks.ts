import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from ".";
import type { Range } from "./models";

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
