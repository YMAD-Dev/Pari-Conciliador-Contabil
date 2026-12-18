import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  reporter: 'list',
  retries: 0,
  use: { ...devices['Desktop Chrome'], baseURL: 'http://127.0.0.1:5180', screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  webServer: { command: 'npm run dev -- --port 5180', url: 'http://127.0.0.1:5180', reuseExistingServer: false, timeout: 30000 },
});
