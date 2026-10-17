// Intentionally omit raw Playwright errors, output, credentials and browser artifacts.
import { realpathSync, writeFileSync } from 'node:fs'
import { basename, sep } from 'node:path'

export default class SafeReporter {
  printsToStdio() { return true }
  onBegin(config) {
    this.outputDir = config.projects?.[0]?.outputDir
    const { evidence, deployedRevision, frontendRevision, frontendOrigin, apiOrigin } = config.metadata
    console.log(JSON.stringify({ evidence, operator_reported_revision: deployedRevision,
      operator_reported_frontend_revision: frontendRevision, frontendOrigin, apiOrigin }))
  }
  onStdOut() {}
  onStdErr() {}
  onError() { console.log(JSON.stringify({ status: 'runner_error', details: 'omitted to protect credentials' })) }
  onTestEnd(test, result) {
    // Playwright writes error-context.md even when trace/video are off. Scrub only
    // that generated file beneath this run's temporary output directory.
    for (const item of result.attachments) {
      if (item.name !== 'error-context' || !item.path || !this.outputDir) continue
      try {
        const root = realpathSync(this.outputDir)
        const file = realpathSync(item.path)
        if (file.startsWith(root + sep) && basename(file) === 'error-context.md')
          writeFileSync(file, 'Browser acceptance failed. Raw error/context omitted to protect credentials.\n')
      } catch { /* Do not print raw attachment errors. */ }
    }
    const attachment = result.attachments.find((item) => item.name === 'safe-network-evidence')
    let rows = []
    try { rows = attachment?.body ? JSON.parse(attachment.body.toString()) : [] } catch { /* Omit malformed evidence. */ }
    if (!Array.isArray(rows)) rows = []
    console.log(JSON.stringify({ case: test.title, status: result.status,
      error_locations: (result.errors ?? []).map((error) => ({ file: error.location?.file ? basename(error.location.file) : 'unknown', line: error.location?.line ?? null, column: error.location?.column ?? null })),
      owner_inspection_required: test.annotations.some((item) => item.type === 'fixture-preserved'),
      requests: rows.map(({ method, path, status, request_id }) => ({ method, path, status, request_id })) }))
  }
  onEnd(result) { console.log(JSON.stringify({ browser_acceptance: result.status })) }
}
