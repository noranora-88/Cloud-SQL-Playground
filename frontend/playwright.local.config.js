import { defineConfig } from '@playwright/test'
import path from 'node:path'

// Frontend mock disabled; Router/JWT/PostgreSQL real, AWS adapters in memory.
export default defineConfig({
  testDir: './tests/browser',
  outputDir: './local-system-results',
  testMatch: '**/local-system.spec.js',
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: 'http://127.0.0.1:4173',
    viewport: { width: 1280, height: 720 },
    trace: 'retain-on-failure',
    video: { mode: 'on', size: { width: 1280, height: 720 } },
  },
  webServer: [
    {
      command: 'python -m tests.local_system --run',
      cwd: path.resolve(import.meta.dirname, '..'),
      url: 'http://127.0.0.1:4180/health',
      reuseExistingServer: false,
      env: { RUN_LOCAL_SYSTEM: '1' },
    },
    {
      command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4173 --strictPort',
      url: 'http://127.0.0.1:4173',
      reuseExistingServer: false,
      env: { VITE_USE_MOCK: 'false', VITE_API_BASE: 'http://127.0.0.1:4180', VITE_ENABLE_REGISTER: 'false' },
    },
  ],
})
