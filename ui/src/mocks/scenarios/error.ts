import type { Scenario } from "./lib";

// The server cannot be reached: every call fails like a network error.
export function error(): Scenario {
  return {
    kind: "error",
    error: { error: { code: "server_error", message: "The llmops server is not reachable." } },
  };
}
