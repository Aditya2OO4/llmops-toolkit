import { ApiError, type Api, type ErrorResponse } from "./models";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "";

async function call<T>(
  method: "GET" | "POST" | "PUT",
  path: string,
  query: Record<string, string | undefined> = {},
  body?: unknown,
): Promise<T> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) if (value) params.set(key, value);
  const qs = params.toString();
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/v1${path}${qs ? `?${qs}` : ""}`, {
      method,
      headers: body === undefined ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("network", "unreachable");
  }
  if (res.status === 401 && !path.startsWith("/auth/")) toLogin();
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ErrorResponse | null;
    const err = body?.error;
    throw new ApiError("http", err?.message ?? res.statusText, res.status, err?.code);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** The session ended (or never began): open the Login screen, then come back here. */
function toLogin() {
  const here = window.location.pathname + window.location.search;
  window.location.assign(`${import.meta.env.BASE_URL}login?next=${encodeURIComponent(here)}`);
}

const get = <T>(path: string, query: Record<string, string | undefined> = {}) => call<T>("GET", path, query);
const appPath = (app: string) => `/apps/${encodeURIComponent(app)}`;

export const httpApi: Api = {
  apps: () => get("/apps"),
  setupStatus: () => get("/setup/status"),
  summary: (app, { env, range }) => get(`${appPath(app)}/summary`, { env, range }),
  insights: (app, { env, status }) => get(`${appPath(app)}/insights`, { env, status, limit: "100" }),
  snooze: (app, id) => call("POST", `${appPath(app)}/insights/${encodeURIComponent(id)}/snooze`),
  requests: (app, { env, range, tab, route, limit }) =>
    get(`${appPath(app)}/requests`, { env, range, tab, route, limit: String(limit) }),
  story: (traceId) => get(`/requests/${encodeURIComponent(traceId)}`),
  ai: (app, { env, range }) => get(`${appPath(app)}/ai`, { env, range }),
  series: (app, { env, range, metric }) => get(`${appPath(app)}/series`, { env, range, metric }),
  appMap: (app, { env, range, limit }) =>
    get(`${appPath(app)}/map`, { env, range, limit: limit === undefined ? undefined : String(limit) }),
  codeMap: (app, { env, range }) => get(`${appPath(app)}/code-map`, { env, range }),
  qualityVersions: (app) => get(`${appPath(app)}/quality/versions`),
  compare: (app, { a, b }) => get(`${appPath(app)}/quality/compare`, { a, b }),
  changes: (app, { env, range }) => get(`${appPath(app)}/changes`, { env, range }),
  advanced: () => get("/advanced"),
  ignoreClient: (app, { env, client, route }) =>
    call("POST", `${appPath(app)}/guard/ignored`, { env }, { client, route: route ?? "" }),
  alerts: (app, { env }) => get(`${appPath(app)}/alerts`, { env }),
  saveAlerts: (app, { env }, body) => call("PUT", `${appPath(app)}/alerts`, { env }, body),
  testAlerts: (app, { env }) => call("POST", `${appPath(app)}/alerts/test`, { env }),
  alertLog: (app, { env }) => get(`${appPath(app)}/alerts/log`, { env }),
  authStatus: () => get("/auth/status"),
  login: (password) => call("POST", "/auth/login", {}, { password }),
  logout: () => call("POST", "/auth/logout"),
};

/** Where the UI expects the server, for error messages. */
export function serverUrl(): string {
  // The mock demo is served from GitHub Pages; its pretend server is the default local one.
  if (import.meta.env.VITE_MOCK === "1" || import.meta.env.MODE === "mock") return "http://localhost:8765";
  return BASE || window.location.origin;
}
