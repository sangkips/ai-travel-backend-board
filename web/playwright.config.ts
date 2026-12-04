import { defineConfig, devices } from "@playwright/test";

// The browser tests drive the app (Vite on 5174) against their own API stack on 18000, which
// `make web-e2e` starts as the safetrail-e2e compose project and removes afterwards.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:5174", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npx vite --port 5174 --strictPort",
    url: "http://localhost:5174",
    env: { SAFETRAIL_API_URL: "http://localhost:18000" },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
