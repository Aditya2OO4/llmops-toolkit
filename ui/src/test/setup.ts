import { configure } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => cleanup());

// jsdom has no matchMedia; the theme code asks for the system preference.
if (typeof window !== "undefined" && !window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList;
}

// findBy*/waitFor wait up to 6 s: the first test in a file also pays for loading the app and, since
// U7, for compiling the lazily loaded screen; test files run in parallel, so shorter waits fail on
// slower machines without anything being wrong.
configure({ asyncUtilTimeout: 6000 });

