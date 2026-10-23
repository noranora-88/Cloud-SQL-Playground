import { test, expect } from '@playwright/test'
import { settings } from './acceptance-settings.mjs'
import { readFileSync } from 'node:fs'

// Owner-run requires approved EMPTY disposable accounts and an active backend.
// Creates one public test share using synthetic sample data; that snapshot persists.
// Disabled recordings + safe reporter omit raw errors, tokens/passwords and request bodies.
const target = settings()
const emptyPrivateSql = readFileSync(new URL('../../../tests/fixture_guard.sql', import.meta.url), 'utf8')
const identities = new Map()
const states = new WeakMap()
const safePaths = new Set(['/auth/login', '/session', '/datasets', '/datasets/import',
  '/api/schema/metadata', '/api/query/execute', '/api/query/history', '/api/dataset/reset', '/api/playground/share'])

async function safeApi(action) {
  try { return await action() }
  catch { throw new Error('API transport failed; raw request details omitted') }
}

function record(state, response, method, path) {
  const headers = response.headers()
  state.requests.push({ method, path, status: response.status(),
    request_id: headers['apigw-requestid'] || headers['x-amzn-requestid'] || '' })
}

test.beforeAll(async ({ request }) => {
  const seen = new Set()
  for (const actor of ['A', 'B']) {
    const response = await safeApi(() => request.post(`${target.api}/auth/login`, { data: target.accounts[actor], maxRedirects: 0 }))
    expect(response.status()).toBe(200)
    const login = await response.json()
    expect(/^[a-f0-9]{12}$/.test(login.user_id)).toBe(true)
    expect(seen.has(login.user_id)).toBe(false)
    seen.add(login.user_id)
    const token = login.token
    const session = await safeApi(() => request.get(`${target.api}/session`, { headers: { authorization: `Bearer ${token}` }, maxRedirects: 0 }))
    expect(session.status()).toBe(404) // 200/409 is not an empty account. No mutation yet.
    identities.set(actor, { uid: login.user_id, token })
  }
})

test.beforeEach(async ({ page, context }, info) => {
  const actor = info.title.startsWith('desktop') ? 'A' : 'B'
  const state = { actor, ...identities.get(actor), candidate: false, owned: false, requests: [], pageErrors: 0 }
  states.set(page, state)
  page.on('pageerror', () => { state.pageErrors += 1 })
  page.on('response', (response) => {
    const url = new URL(response.url())
    const basePath = new URL(target.api).pathname.replace(/\/$/, '')
    const path = url.pathname.slice(basePath.length)
    if (url.origin === target.apiOrigin && safePaths.has(path)) {
      record(state, response, response.request().method(), path)
    }
  })
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    const allowed = [target.frontend, target.apiOrigin].includes(url.origin)
      || (url.protocol === 'blob:' && url.pathname.startsWith(`${target.frontend}/`)) || url.protocol === 'data:'
    return allowed ? route.continue() : route.abort()
  })
})

async function withLeaseRetry(action) {
  let response
  for (let attempt = 0; attempt < 10; attempt += 1) {
    response = await safeApi(action)
    if (response.status() !== 409) return response
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  return response
}

async function login(page) {
  const state = states.get(page)
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true })).toBeVisible()
  // Native setters avoid including the password in locator.fill failure call logs.
  await page.evaluate(({ email, password }) => {
    for (const [type, value] of [['email', email], ['password', password]]) {
      const input = document.querySelector(`input[type="${type}"]`)
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value)
      input.dispatchEvent(new Event('input', { bubbles: true }))
    }
  }, target.accounts[state.actor])
  const result = page.waitForResponse((r) => r.url() === `${target.api}/auth/login` && r.request().method() === 'POST')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  expect((await result).status()).toBe(200) // A mocked frontend cannot satisfy this.
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  expect(await page.evaluate(() => sessionStorage.getItem('sqlpg_user_id'))).toBe(state.uid)
  await expect(page.locator('.mock-tools')).toHaveCount(0)
}

async function create(page, request) {
  const state = states.get(page)
  const responsePromise = page.waitForResponse((r) => r.url() === `${target.api}/session` && r.request().method() === 'POST')
  state.candidate = true // A lost response can still have created a session.
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  const response = await responsePromise
  expect(response.status()).toBe(201)
  const body = await response.json()
  expect(body.user_id).toBe(state.uid)
  expect(body.schema_name).toBe('workspace')
  const metadata = await withLeaseRetry(() => request.get(`${target.api}/api/schema/metadata`,
    { headers: { authorization: `Bearer ${state.token}` }, maxRedirects: 0 }))
  record(state, metadata, 'GET', '/api/schema/metadata')
  expect(metadata.status()).toBe(200)
  const schema = await metadata.json()
  // Do not delete a dangling pre-existing schema or a fixture we cannot identify.
  expect(schema.user_id).toBe(state.uid)
  expect(schema.schema).toBe('workspace')
  expect(schema.tables.every((table) => table.read_only === true)).toBe(true)
  const footprint = await withLeaseRetry(() => request.post(`${target.api}/api/query/execute`,
    { headers: { authorization: `Bearer ${state.token}` }, data: { sql: emptyPrivateSql }, maxRedirects: 0 }))
  record(state, footprint, 'POST', '/api/query/execute')
  expect(footprint.status()).toBe(200)
  expect((await footprint.json()).rows).toEqual([['workspace', `stu_${state.uid}`, false, false, false, 0, 0, 0, 0]])
  state.owned = true
  expect(schema.tables).toHaveLength(14)
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
}

// The Inspector groups tables: the private group (workspace) starts open, the sample groups closed.
function group(page, title) {
  return page.locator('.schema-dataset-group').filter({ has: page.getByRole('button', { name: new RegExp(title) }) })
}

async function openGroup(page, title) {
  // Below 601px the whole Inspector starts closed.
  const explorer = page.locator('details.table-explorer')
  if (!await explorer.evaluate((node) => node.open)) await explorer.locator(':scope > summary').click()
  await expect(group(page, title), `Inspector has no group "${title}": are the shared samples installed (setup_databases)?`).toHaveCount(1)
  const toggle = group(page, title).getByRole('button', { name: new RegExp(title) })
  if (await toggle.getAttribute('aria-expanded') !== 'true') await toggle.click()
  await expect(toggle).toHaveAttribute('aria-expanded', 'true')
}

async function sql(page, value, review = false) {
  await page.locator('.monaco-editor textarea').focus()
  await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.insertText(value)
  await expect.poll(() => page.evaluate(expected => sessionStorage.getItem('sqlpg_draft_' + sessionStorage.getItem('sqlpg_user_id')) === expected, value)).toBe(true)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  if (review) {
    const modal = page.locator('.modal-card[role="dialog"]')
    await expect(modal).toBeVisible()
    expect(await modal.locator('#modal-desc').textContent()).toContain('ตรวจคำสั่ง SQL')
    await modal.getByRole('button', { name: 'ยืนยันรัน SQL' }).click()
    await expect(modal).toBeHidden()
  }
}

test.afterEach(async ({ page, request }, info) => {
  const state = states.get(page)
  if (!state) return
  try {
    if (state.owned) {
      const response = await withLeaseRetry(() => request.delete(`${target.api}/session`,
        { headers: { authorization: `Bearer ${state.token}` }, maxRedirects: 0 }))
      record(state, response, 'DELETE', '/session')
      expect([200, 404]).toContain(response.status())
      const absent = await safeApi(() => request.get(`${target.api}/session`, { headers: { authorization: `Bearer ${state.token}` }, maxRedirects: 0 }))
      record(state, absent, 'GET', '/session')
      expect(absent.status()).toBe(404)
    } else if (state.candidate) {
      info.annotations.push({ type: 'fixture-preserved', description: 'owner inspection required' })
    }
  } catch (error) {
    if (state.candidate) info.annotations.push({ type: 'fixture-preserved', description: 'cleanup not confirmed; owner inspection required' })
    throw error
  } finally {
    await info.attach('safe-page-state', { body: Buffer.from(JSON.stringify({ pathname: new URL(page.url()).pathname, pageErrors: state.pageErrors })), contentType: 'application/json' })
    await info.attach('safe-network-evidence', { body: Buffer.from(JSON.stringify(state.requests)), contentType: 'application/json' })
  }
})

test('desktop browser: real login/CORS, shared/private ER, CSV, History reload and public share', async ({ page, request }) => {
  await login(page)
  await create(page, request)
  await sql(page, 'CREATE TABLE "sample_school.students" (id int PRIMARY KEY);', true)
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, 'INSERT INTO "sample_school.students" VALUES (99);', true)
  const titles = page.locator('.er-title').filter({ hasText: /^sample_school\.students$/ })
  await expect(titles).toHaveCount(2)
  expect(new Set(await titles.evaluateAll((nodes) => nodes.map((node) => node.parentElement.getAttribute('transform')))).size).toBe(2)
  await openGroup(page, 'ตัวอย่างกลาง: School')
  const shared = group(page, 'ตัวอย่างกลาง: School').locator('details').filter({ hasText: 'sample_school.students' }).filter({ hasText: 'อ่านอย่างเดียว' })
  await shared.getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).click()
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(5)
  await openGroup(page, 'พื้นที่ส่วนตัว')
  const own = group(page, 'พื้นที่ส่วนตัว').locator('details').filter({ hasText: 'sample_school.students' }).filter({ hasNotText: 'อ่านอย่างเดียว' })
  await own.getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).click()
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody')).toContainText('99')
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  const query = 'SELECT student_id, name FROM students ORDER BY student_id LIMIT 2;'
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, query)
  const rows = page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')
  await expect(rows).toHaveCount(2)
  const firstName = await rows.first().locator('td').nth(1).textContent()
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export CSV', exact: true }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('result.csv')
  const chunks = []
  for await (const chunk of await download.createReadStream()) chunks.push(chunk)
  const bytes = Buffer.concat(chunks)
  expect([...bytes.subarray(0, 3)]).toEqual([239, 187, 191])
  expect(bytes.toString('utf8')).toContain(firstName)
  expect(bytes.toString('utf8').split(/\r?\n/).filter(Boolean)).toHaveLength(3)
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await page.reload() // Also checks static-host SPA deep-link behavior.
  await expect(page.getByRole('cell', { name: query, exact: true })).toBeVisible()
  await page.getByRole('row').filter({ has: page.getByRole('cell', { name: query, exact: true }) })
    .getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).click()
  await page.getByRole('button', { name: 'แชร์ SQL สาธารณะ', exact: true }).click()
  const share = page.locator('.share-link a')
  await expect(share).toBeVisible()
  const shareUrl = await share.getAttribute('href')
  await page.getByRole('button', { name: 'ออกจากระบบ', exact: true }).click()
  await page.goto(shareUrl)
  await expect(page.locator('pre')).toContainText(query)
  expect(states.get(page).pageErrors).toBe(0)
})

test('mobile browser: company exercises, isolated History and invalid auth redirect', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)
  await create(page, request)
  await page.getByLabel('เลือกชุดข้อมูล', { exact: true }).selectOption('company')
  const importedResponse = page.waitForResponse((r) => r.url() === `${target.api}/datasets/import` && r.request().method() === 'POST')
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  const imported = await importedResponse
  expect(imported.status()).toBe(200)
  expect((await imported.json()).rows_imported).toEqual({ departments: 8, employees: 120, payroll: 1440, projects: 15, project_assignments: 300 })
  for (const title of ['พื้นที่ส่วนตัว', 'ตัวอย่างกลาง: School', 'ตัวอย่างกลาง: Shop', 'ตัวอย่างกลาง: Company']) await openGroup(page, title)
  await expect(page.locator('.schema-dataset-group details')).toHaveCount(19)
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(page.locator('#exercises-panel li.exercise')).toHaveCount(10)
  await page.locator('#exercises-panel li.exercise').first().getByRole('button', { name: /^เริ่มทำข้อนี้/ }).click()
  await expect(page.getByRole('region', { name: 'โจทย์ที่กำลังทำ' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391)
  const isHistory = (r) => new URL(r.url()).origin === target.apiOrigin
    && new URL(r.url()).pathname === `${new URL(target.api).pathname.replace(/\/$/, '')}/api/query/history`
    && r.request().method() === 'GET'
  const validHistory = page.waitForResponse(isHistory)
  await page.getByRole('link', { name: 'History', exact: true }).click()
  expect((await validHistory).status()).toBe(200)
  await expect(page.getByRole('heading', { name: 'ประวัติ Query', exact: true })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'SELECT student_id, name FROM students ORDER BY student_id LIMIT 2;', exact: true })).toHaveCount(0)
  await page.evaluate(() => sessionStorage.setItem('sqlpg_token', 'invalid-signature'))
  const rejectedHistory = page.waitForResponse(isHistory)
  await page.reload()
  expect([401, 403]).toContain((await rejectedHistory).status())
  await expect(page).toHaveURL(`${target.frontend}/login`)
  await expect(page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true })).toBeVisible()
  expect(await page.evaluate(() => sessionStorage.getItem('sqlpg_token') === null && sessionStorage.getItem('sqlpg_user_id') === null)).toBe(true)
  expect(states.get(page).pageErrors).toBe(0)
  if (process.env.BROWSER_SUCCESS_SCREENSHOT) await page.screenshot({ path: process.env.BROWSER_SUCCESS_SCREENSHOT })
})
