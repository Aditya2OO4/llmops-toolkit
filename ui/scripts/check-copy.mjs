// Plain-language gate (docs/PRODUCT_UX.md P3 and Section 8).
// 1. No banned jargon in src/copy/en.ts above the `details` / `advanced` sections.
// 2. No user-facing text written directly in components: JSX text and aria/title/alt/placeholder
//    attributes must come from the copy module.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const BANNED = [
  "error rate", "latency", "p50", "p95", "p99", "throughput", "rps", "trace", "traces",
  "span", "spans", "ttft", "service", "services", "env", "faithfulness", "relevance",
  "citation_present", "valid_json", "recall_at_k", "baseline", "anomaly", "anomalies",
  "histogram", "label", "labels", "series", "scrape", "promql", "otlp",
];
const bannedRe = new RegExp(`\\b(${BANNED.map((w) => w.replace(/ /g, "\\s+")).join("|")})\\b`, "i");
const problems = [];

// 1. copy file: only the part before the expert sections is checked
const copyPath = join(ROOT, "src/copy/en.ts");
const copy = readFileSync(copyPath, "utf8");
const cut = copy.search(/^ {2}details:/m);
const plain = cut === -1 ? copy : copy.slice(0, cut);
const strings = /(["'`])((?:\\.|(?!\1)[^\\])*)\1/g;
plain.split("\n").forEach((line, i) => {
  if (line.trim().startsWith("//") || line.trim().startsWith("import")) return;
  for (const m of line.matchAll(strings)) {
    const hit = m[2].match(bannedRe);
    if (hit) problems.push(`src/copy/en.ts:${i + 1}: "${hit[0]}" is jargon (see PRODUCT_UX Section 8)`);
  }
});

// 2. components and screens: no literal text
function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}
const jsxText = />\s*([^<>{}\s][^<>{}]*?)\s*</g;
const attr = /\b(aria-label|title|alt|placeholder)="([^"]*[A-Za-z][^"]*)"/g;
for (const path of files(join(ROOT, "src"))) {
  if (!path.endsWith(".tsx") || path.endsWith(".test.tsx")) continue;
  const rel = relative(ROOT, path).replace(/\\/g, "/");
  readFileSync(path, "utf8").split("\n").forEach((line, i) => {
    for (const m of line.matchAll(jsxText)) {
      if (/[A-Za-z]/.test(m[1]) && !/^[\w.]+\s*(=>|&&|\|\|)/.test(m[1])) {
        problems.push(`${rel}:${i + 1}: text "${m[1]}" must come from src/copy/en.ts`);
      }
    }
    for (const m of line.matchAll(attr)) {
      problems.push(`${rel}:${i + 1}: ${m[1]}="${m[2]}" must come from src/copy/en.ts`);
    }
  });
}

if (problems.length) {
  console.error(problems.join("\n"));
  console.error(`\nlint:copy found ${problems.length} problem(s).`);
  process.exit(1);
}
console.log("lint:copy: plain language OK");
