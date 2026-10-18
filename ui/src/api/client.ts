import { ApiError, type Api, type ErrorResponse } from "./models";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "";

async function get<T>(path: string, query: Record<string, string | undefined> = {}): Promise<T> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) if (value) params.set(key, value);
  const qs = params.toString();
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/v1${path}${qs ? `?${qs}` : ""}`, {
      headers: { Accept: "application/json" },
    });
  } catch {
    throw new ApiError("network", "unreachable");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ErrorResponse | null;
    const err = body?.error;
    throw new ApiError("http", err?.message ?? res.statusText, res.status, err?.code);
  }
  return (await res.json()) as T;
}

export const httpApi: Api = {
  apps: () => get("/apps"),
  setupStatus: () => get("/setup/status"),
  summary: (app, { env, range }) =>
    get(`/apps/${encodeURIComponent(app)}/summary`, { env, range }),
};

/** Where the UI expects the server, for error messages. */
export function serverUrl(): string {
  // The mock demo is served from GitHub Pages; its pretend server is the default local one.
  if (import.meta.env.VITE_MOCK === "1" || import.meta.env.MODE === "mock") return "http://localhost:8765";
  return BASE || window.location.origin;
}
