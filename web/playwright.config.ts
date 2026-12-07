import { defineConfig, devices } from 'playwright/test'

/** E2E roda contra um ambiente com API configurada (VITE_API_URL real).
 *  Defina E2E_BASE_URL (ex.: http://localhost:5173) e inicie o front antes. */
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    ...devices['Desktop Chrome'],
  },
})
