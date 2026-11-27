import { defineConfig, devices } from '@playwright/test'

// End-to-end tests run against a live stack started with `make demo` (or `make demo-fresh`).
// TG_BASE_URL / TG_CREDENTIALS can point at another running instance.
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  fullyParallel: false, // one shared demo stack
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.TG_BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
