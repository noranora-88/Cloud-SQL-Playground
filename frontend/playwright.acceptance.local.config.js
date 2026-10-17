import local from './playwright.local.config.js'
import { outputDirectory } from './tests/browser/acceptance-output.mjs'

// Rehearse the SAME owner-run suite on isolated local services with simulated AWS.
Object.assign(process.env, { RUN_BROWSER_ACCEPTANCE: '1', BROWSER_FRONTEND_URL: 'http://127.0.0.1:4173',
  BROWSER_API_URL: 'http://127.0.0.1:4180', BROWSER_DEPLOYED_SHA: '0'.repeat(40), BROWSER_FRONTEND_SHA: '0'.repeat(40),
  BROWSER_A_EMAIL: 'student1@test.com', BROWSER_A_PASSWORD: 'Demo#2026',
  BROWSER_B_EMAIL: 'student2@test.com', BROWSER_B_PASSWORD: 'Demo#2026' })
export default { ...local, testMatch: '**/browser-acceptance.spec.js',
  outputDir: outputDirectory(), reporter: './tests/browser/safe-reporter.mjs',
  timeout: 120_000, expect: { timeout: 20_000 },
  metadata: { evidence: 'local-rehearsal-AWS-simulated', deployedRevision: '0'.repeat(40), frontendRevision: '0'.repeat(40),
    frontendOrigin: 'http://127.0.0.1:4173', apiOrigin: 'http://127.0.0.1:4180' },
  use: { ...local.use, trace: 'off', video: 'off', screenshot: 'off', acceptDownloads: true },
}
