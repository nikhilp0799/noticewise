import { defineConfig, devices } from "@playwright/test";

const PORT = 3100;
export const ADMIN_SECRET = "e2e-admin-secret-0123456789";

/**
 * End-to-end tests against the production build (`npm run build` first), in installed
 * Google Chrome, with the in-memory database. One worker: the tests share the server's
 * rate limits and database.
 */
export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: `http://localhost:${PORT}`,
    channel: "chrome",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], channel: "chrome" },
      testIgnore: /mobile\.spec\.ts/,
    },
    {
      name: "mobile",
      use: { ...devices["Pixel 7"], channel: "chrome" },
      testMatch: /mobile\.spec\.ts/,
    },
  ],
  webServer: {
    command: `npx next start -p ${PORT}`,
    url: `http://localhost:${PORT}/admin/results`, // 401 counts as up
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      LANDING_LOCAL_DB: "1",
      ADMIN_SECRET,
      CRON_SECRET: "e2e-cron-secret",
      NEXT_TELEMETRY_DISABLED: "1",
    },
  },
});
