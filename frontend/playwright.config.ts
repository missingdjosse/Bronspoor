import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  timeout: 240_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: 'list',
  outputDir: '../artifacts/playwright',
  use: {
    channel: 'chromium',
    actionTimeout: 15_000,
    baseURL: 'http://127.0.0.1:5173',
    viewport: { width: 1440, height: 1100 },
    trace: 'retain-on-failure',
  },
});
