import { httpApi } from "./client";
import { mockApi } from "./mockClient";
import type { Api } from "./models";

/** True in the mock build (`VITE_MOCK=1` or `--mode mock`): fixtures instead of a server. */
export const isMock = import.meta.env.VITE_MOCK === "1" || import.meta.env.MODE === "mock";

export const api: Api = isMock ? mockApi : httpApi;
