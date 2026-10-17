import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests/browser',
  testIgnore: ['**/local-system.spec.js', '**/browser-acceptance.spec.js', '**/*.node.test.mjs', '**/*.network.spec.js'],
  // The first Monaco load on a cold dev server is slow; run serially with roomy timeouts.
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: 'http://127.0.0.1:4173',
    channel: process.env.PW_BROWSER_CHANNEL || undefined,
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4173 --strictPort',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: false,
    env: { VITE_USE_MOCK: 'true', VITE_ENABLE_REGISTER: 'false' },
  },
})
