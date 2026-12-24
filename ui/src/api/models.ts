// Friendly names for the generated API types (src/api/types.ts comes from `npm run gen:api`).
import type { components } from "./types";

type S = components["schemas"];
export type AppsResponse = S["AppsResponse"];
export type AppItem = S["AppItem"];
export type SetupStatus = S["SetupStatus"];
export type Summary = S["Summary"];
export type Verdict = S["Verdict"];
export type Insight = S["Insight"];
export type InsightsResponse = S["InsightsResponse"];
export type InsightStatus = Insight["status"];
export type RequestRow = S["RequestRow"];
export type RequestsResponse = S["RequestsResponse"];
export type RequestStory = S["RequestStory"];
export type RequestTab = "failed" | "slowest" | "recent";
export type AppMap = S["AppMap"];
export type MapStep = S["MapStep"];
export type MapEdge = S["MapEdge"];
export type CodeMapAnswer = S["CodeMapAnswer"];
export type CodeGraph = S["CodeGraph"];
export type CodeNode = S["CodeNode"];
export type CodeEdge = S["CodeEdge"];
export type CodeNodeRuntime = S["CodeNodeRuntime"];
export type UnmappedStep = S["UnmappedStep"];
export type AiUsage = S["AiUsage"];
export type AiGroup = S["AiGroup"];
export type Series = S["Series"];
export type SeriesMetric = Series["metric"];
export type QualityVersions = S["QualityVersions"];
export type QualityVersion = S["QualityVersion"];
export type QualityCompare = S["QualityCompare"];
export type CheckCompare = S["CheckCompare"];
export type WorseCase = S["WorseCase"];
export type ChangesResponse = S["ChangesResponse"];
export type IgnoredResponse = S["IgnoredResponse"];
export type AlertSettings = S["AlertSettings"];
export type AlertSettingsIn = S["AlertSettingsIn"];
export type SendTestResponse = S["SendTestResponse"];
export type SendLogResponse = S["SendLogResponse"];
export type Advanced = S["Advanced"];
export type Component = S["Component"];
export type ErrorResponse = S["ErrorResponse"];
export type AuthStatus = S["AuthStatus"];
export type Range = Summary["range"];

export interface Api {
  apps(): Promise<AppsResponse>;
  setupStatus(): Promise<SetupStatus>;
  summary(app: string, query: { env?: string; range: Range }): Promise<Summary>;
  insights(app: string, query: { env?: string; status: InsightStatus }): Promise<InsightsResponse>;
  snooze(app: string, id: string): Promise<Insight>;
  requests(
    app: string,
    query: { env?: string; range: Range; tab: RequestTab; route?: string; limit: number },
  ): Promise<RequestsResponse>;
  story(traceId: string): Promise<RequestStory>;
  ai(app: string, query: { env?: string; range: Range }): Promise<AiUsage>;
  series(app: string, query: { env?: string; range: Range; metric: SeriesMetric }): Promise<Series>;
  appMap(app: string, query: { env?: string; range: Range; limit?: number }): Promise<AppMap>;
  /** Everything found in the code (read, never run), with what ran laid on top. */
  codeMap(app: string, query: { env?: string; range: Range }): Promise<CodeMapAnswer>;
  qualityVersions(app: string): Promise<QualityVersions>;
  compare(app: string, query: { a?: string; b?: string }): Promise<QualityCompare>;
  changes(app: string, query: { env?: string; range: Range }): Promise<ChangesResponse>;
  advanced(): Promise<Advanced>;
  /** Guard: stop telling me about this visitor (or, with a route, about that page for them). */
  ignoreClient(app: string, query: { env?: string; client: string; route?: string }): Promise<IgnoredResponse>;
  /** Guard alerts (G3): settings, save, a test message, and the last sends. */
  alerts(app: string, query: { env?: string }): Promise<AlertSettings>;
  saveAlerts(app: string, query: { env?: string }, body: AlertSettingsIn): Promise<AlertSettings>;
  testAlerts(app: string, query: { env?: string }): Promise<SendTestResponse>;
  alertLog(app: string, query: { env?: string }): Promise<SendLogResponse>;
  /** Sign-in (0.2.0): only when the server has a password (`llmops password`). */
  authStatus(): Promise<AuthStatus>;
  login(password: string): Promise<void>;
  logout(): Promise<void>;
}

/** A failed API call. `network` means the server could not be reached at all. */
export class ApiError extends Error {
  constructor(
    readonly kind: "network" | "http",
    message: string,
    readonly status?: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
