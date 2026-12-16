import { defineConfig } from "@playwright/test";

/** E2E needs the API (uvicorn :8000) and the web app (next dev :3000) running; BASE_URL overrides for a deployed preview. */
export default defineConfig({
  testDir: "e2e",
  timeout: 180_000,
  use: { baseURL: process.env.BASE_URL ?? "http://localhost:3000", viewport: { width: 1440, height: 900 } },
  reporter: "list",
});
