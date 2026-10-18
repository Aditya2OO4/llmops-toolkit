// Design-token gate (docs/DESIGN_SYSTEM.md): raw colors and pixel sizes live only in tokens.css.
// Media queries are exempt (CSS variables cannot be used inside them).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const RAW = /#[0-9a-fA-F]{3,8}\b|\b\d+(\.\d+)?px\b|\brgba?\(|\bhsla?\(/;

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

const problems = [];
for (const path of files(join(ROOT, "src"))) {
  if (!path.endsWith(".css") || path.endsWith("tokens.css")) continue;
  const rel = relative(ROOT, path).replace(/\\/g, "/");
  readFileSync(path, "utf8").split("\n").forEach((line, i) => {
    const code = line.replace(/\/\*.*?\*\//g, "");
    if (/^\s*@(media|import)/.test(code)) return;
    if (RAW.test(code)) problems.push(`${rel}:${i + 1}: use a token from tokens.css: ${line.trim()}`);
  });
}

if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log("check-tokens: tokens only OK");
