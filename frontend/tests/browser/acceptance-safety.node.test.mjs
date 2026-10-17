import test from 'node:test'
import assert from 'node:assert/strict'
import { settings } from './acceptance-settings.mjs'
import Reporter from './safe-reporter.mjs'
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync, realpathSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, sep } from 'node:path'

const env = { RUN_BROWSER_ACCEPTANCE: '1', BROWSER_FRONTEND_URL: 'http://frontend.example',
  BROWSER_API_URL: 'https://api.example', BROWSER_DEPLOYED_SHA: '0'.repeat(40), BROWSER_FRONTEND_SHA: '0'.repeat(40),
  BROWSER_A_EMAIL: 'a@test.com', BROWSER_A_PASSWORD: 'password-secret-a',
  BROWSER_B_EMAIL: 'b@test.com', BROWSER_B_PASSWORD: 'password-secret-b' }

test('explicit gate and valid distinct accounts are required', () => {
  assert.throws(() => settings({ ...env, RUN_BROWSER_ACCEPTANCE: '' }))
  assert.throws(() => settings({ ...env, BROWSER_B_EMAIL: env.BROWSER_A_EMAIL }))
  assert.throws(() => settings({ ...env, BROWSER_DEPLOYED_SHA: 'short' }))
  assert.equal(settings(env).apiOrigin, 'https://api.example')
})

test('URL errors never echo embedded credentials', () => {
  for (const url of ['https://user:secret@api.example', 'not-a-url-secret', 'http://api.example', 'https://api.example?token=secret']) {
    assert.throws(() => settings({ ...env, BROWSER_API_URL: url }), (error) => !error.message.includes('secret'))
  }
})

test('safe reporter omits raw errors, streams and extra attachment fields', () => {
  const output = []
  const original = console.log
  console.log = (line) => output.push(line)
  try {
    const reporter = new Reporter()
    reporter.onStdOut('password-secret-a'); reporter.onStdErr('token-secret-b')
    reporter.onError(new Error('token-secret-c'))
    reporter.onTestEnd({ title: 'case', annotations: [] }, { status: 'failed', errors: [{ message: 'password-secret-d' }],
      attachments: [{ name: 'safe-network-evidence', body: Buffer.from(JSON.stringify([{ path: '/session', status: 200,
        request_id: 'request-id', token: 'token-secret-e' }])) }] })
    reporter.onTestEnd({ title: 'bad attachment', annotations: [] }, { status: 'failed',
      attachments: [{ name: 'safe-network-evidence', body: Buffer.from('token-secret-f') }] })
    assert.ok(!output.join('').includes('secret'))
    assert.ok(output.join('').includes('request-id'))
  } finally { console.log = original }
})

test('failure-context scrub touches only generated files inside the run output', () => {
  const root = mkdtempSync(join(tmpdir(), 'cloud-aws-reporter-proof-'))
  const allowed = join(root, 'allowed')
  mkdirSync(allowed)
  const inside = join(allowed, 'case'); mkdirSync(inside)
  const file = join(inside, 'error-context.md')
  const outside = join(root, 'error-context.md')
  writeFileSync(file, 'fake-private-token'); writeFileSync(outside, 'preserve-unrelated-file')
  const original = console.log
  console.log = () => {}
  try {
    const reporter = new Reporter()
    reporter.onBegin({ projects: [{ outputDir: allowed }], metadata: {} })
    reporter.onTestEnd({ title: 'case', annotations: [] }, { status: 'failed', attachments: [
      { name: 'error-context', path: file }, { name: 'error-context', path: outside }] })
    assert.ok(!readFileSync(file, 'utf8').includes('fake-private-token'))
    assert.equal(readFileSync(outside, 'utf8'), 'preserve-unrelated-file')
  } finally {
    console.log = original
    const resolved = realpathSync(root)
    assert.ok(resolved.startsWith(realpathSync(tmpdir()) + sep))
    assert.ok(resolved.split(sep).at(-1).startsWith('cloud-aws-reporter-proof-'))
    rmSync(resolved, { recursive: true }) // Only this freshly created, validated test fixture.
  }
})
