import { defineConfig } from '@playwright/test'
import base from './playwright.admin.config.js'

export default defineConfig({
  ...base,
  testIgnore: [],
  testMatch: '**/admin.network.spec.js',
  webServer: { ...base.webServer, env: { VITE_USE_MOCK: 'false', VITE_API_BASE: 'https://admin-test.invalid' } },
})
