// Code shown on Setup. Code, not prose: it is copied into the person's app as-is, so it lives here and
// not in the copy module. Keep it in step with docs/quickstart.md and the public SDK API.

/** The optional click-timing script (Setup step 4). Served by the server itself; nothing third-party. */
export function beaconSnippet(url: string, key: string, app = "my-app"): string {
  return `<script src="${url}/guard.js" data-service="${app}" data-env="production" data-key="${key}" defer></script>`;
}

/** App map hint: how to see inside a request. */
export const STEP_SNIPPET = ['with lo.span("find_documents"):  # wrap the work you want to see', "    ..."].join("\n");

export type Framework = "fastapi" | "celery" | "python";
export const FRAMEWORKS: Framework[] = ["fastapi", "celery", "python"];

export const INSTALL = "pip install llmops-toolkit";
export const DOCTOR = "llmops doctor";

const pyString = (value: string) => JSON.stringify(value); // a valid Python string literal for URLs and keys

/** The lines to paste. `apiKey` null means the server has no key; the person sets it once it does. */
export function snippet(framework: Framework, url: string, apiKey: string | null): string {
  const args = [`service="my-app"`, `url=${pyString(url)}`];
  if (apiKey) args.push(`api_key=${pyString(apiKey)}`);
  // one argument per line: the key stays visible on a phone instead of scrolling off to the side
  const lines = ["import llmops_toolkit as lo", "", "lo.init(", ...args.map((a) => `    ${a},`), ")"];
  if (framework === "fastapi") lines.push("lo.instrument_fastapi(app)  # after app = FastAPI()");
  if (framework === "celery") lines.push("lo.instrument_celery(celery_app)  # after celery_app = Celery(...)");
  if (framework === "python") lines.push("", 'with lo.span("my-step"):  # wrap work you want to see', "    ...");
  return lines.join("\n");
}
