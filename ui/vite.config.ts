/// <reference types="vitest/config" />
import { copyFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// GitHub Pages has no single-page-app fallback: a copy of index.html as 404.html makes deep
// links (e.g. /apps/demo/ai) work in the published mock demo.
function pagesFallback(): Plugin {
  return {
    name: "pages-404",
    apply: "build",
    closeBundle() {
      const index = resolve(import.meta.dirname, "dist/index.html");
      if (existsSync(index)) copyFileSync(index, resolve(import.meta.dirname, "dist/404.html"));
    },
  };
}

export default defineConfig(({ mode }) => ({
  // ui.yml builds the Pages demo with VITE_MOCK=1; `npm run build:mock` uses --mode mock.
  plugins: [react(), ...(mode === "mock" || process.env.VITE_MOCK === "1" ? [pagesFallback()] : [])],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8765" },
  },
  preview: { port: 4173, strictPort: true },
  build: { sourcemap: false, assetsInlineLimit: 0 },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: { modules: { classNameStrategy: "non-scoped" } },
  },
}));
