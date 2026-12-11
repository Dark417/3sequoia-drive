import { defineConfig } from '@playwright/test';

// Servers are started by scripts/verify.py (or scripts/dev.py), not by Playwright.
export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  outputDir: 'tests/test-results',
  use: { baseURL: `http://localhost:${process.env.UI_PORT ?? '5173'}` }, // UI_PORT: same variable scripts/dev.py reads
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
});
