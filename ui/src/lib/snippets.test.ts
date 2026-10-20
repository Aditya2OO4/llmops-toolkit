import { describe, expect, it } from "vitest";
import { snippet } from "./snippets";

describe("setup snippets", () => {
  it("fills in the server address and key, one argument per line", () => {
    const code = snippet("fastapi", "http://localhost:8765", "dev-key-123");
    expect(code.split("\n")).toEqual([
      "import llmops_toolkit as lo",
      "",
      "lo.init(",
      '    service="my-app",',
      '    url="http://localhost:8765",',
      '    api_key="dev-key-123",',
      ")",
      "lo.instrument_fastapi(app)  # after app = FastAPI()",
    ]);
  });

  it("has a version for each kind of app", () => {
    expect(snippet("celery", "http://x", "k")).toContain("lo.instrument_celery(celery_app)");
    expect(snippet("python", "http://x", "k")).toContain('with lo.span("my-step"):');
  });

  it("leaves the key out when the server has none", () => {
    expect(snippet("python", "http://x", null)).not.toContain("api_key");
  });

  it("writes values as valid Python strings", () => {
    const code = snippet("python", 'http://a"b', String.raw`k\1`);
    expect(code).toContain(String.raw`url="http://a\"b",`);
    expect(code).toContain(String.raw`api_key="k\\1",`);
  });
});
