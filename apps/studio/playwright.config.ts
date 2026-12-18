import { defineConfig, devices } from '@playwright/test';

const testPort = Number(process.env.PARI_TEST_PORT || 5180);

export default defineConfig({
  testDir: './tests',
  testMatch: '**/*.spec.ts',
  fullyParallel: false,
  reporter: 'list',
  retries: 0,
  use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${testPort}`, screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  webServer: { command: `npm run dev -- --port ${testPort}`, url: `http://127.0.0.1:${testPort}`, reuseExistingServer: false, timeout: 30000 },
});
