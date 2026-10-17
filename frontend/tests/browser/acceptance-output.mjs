import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

// Outside Vite's watched tree: Windows locks Chromium's temporary download files.
export function outputDirectory() {
  process.env.PLAYWRIGHT_NO_COPY_PROMPT = '1' // Playwright 1.63: omit failure page snapshots.
  return mkdtempSync(join(tmpdir(), 'cloud-aws-browser-acceptance-'))
}
