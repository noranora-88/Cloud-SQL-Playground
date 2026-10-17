import { defineConfig } from '@playwright/test'
import { settings } from './tests/browser/acceptance-settings.mjs'
import { outputDirectory } from './tests/browser/acceptance-output.mjs'

// Owner invokes this after deployment, with two approved empty test accounts.
// No webServer, trace, video or screenshot. Never run against AWS from local rehearsal.
const target = settings()
export default defineConfig({
  testDir: './tests/browser', testMatch: '**/browser-acceptance.spec.js',
  outputDir: outputDirectory(), reporter: './tests/browser/safe-reporter.mjs',
  workers: 1, fullyParallel: false, retries: 0, timeout: 120_000,
  expect: { timeout: 20_000 },
  metadata: { evidence: 'owner-run', deployedRevision: target.sha, frontendRevision: target.frontendSha, frontendOrigin: target.frontend, apiOrigin: target.apiOrigin },
  use: { baseURL: target.frontend, trace: 'off', video: 'off', screenshot: 'off', acceptDownloads: true },
})
