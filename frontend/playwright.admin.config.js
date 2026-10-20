import { defineConfig } from '@playwright/test'
import base from './playwright.config.js'

export default defineConfig({
  ...base,
  testMatch: '**/admin.spec.js',
  use: { ...base.use, launchOptions: { executablePath: process.env.PW_EXECUTABLE_PATH || undefined } },
})
