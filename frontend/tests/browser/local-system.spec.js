import { test, expect } from '@playwright/test'

const cleanupTokens = new WeakMap()

test.beforeEach(async ({ context }) => {
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    const blob = url.protocol === 'blob:' && url.pathname.startsWith('http://127.0.0.1:4173/')
    return url.hostname === '127.0.0.1' || blob ? route.continue() : route.abort()
  })
})

async function login(page, email = 'student1@test.com') {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill(email)
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'สร้าง Playground', exact: true })).toBeEnabled()
  cleanupTokens.set(page, await page.evaluate(() => sessionStorage.getItem('sqlpg_token')))
}

// The editor asks before it runs SQL that may change data or calls a function. Each call says
// whether that dialog must appear: a missing one fails here, and an unexpected one fails here too.
async function sql(page, value, { review = false } = {}) {
  await page.locator('.monaco-editor textarea').focus()
  await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.insertText(value)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  const modal = page.locator('.modal-card[role="dialog"]')
  if (review) {
    await expect(modal).toBeVisible()
    await modal.getByRole('button', { name: 'ยืนยันรัน SQL' }).click()
  }
  await expect(modal).toBeHidden()
}

test.afterEach(async ({ page, request }) => {
  const token = cleanupTokens.get(page)
  if (!token) return
  // A render can finish before its metadata refresh releases the session lease.
  // Never silently leave a fixture behind when cleanup races that request.
  let response
  for (let attempt = 0; attempt < 10; attempt += 1) {
    response = await request.delete('http://127.0.0.1:4180/session', { headers: { authorization: `Bearer ${token}` } })
    if (response.status() !== 409) break
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  expect([200, 404]).toContain(response.status())
})

test('real local backend: create/import/query/ER/history/company/reset/share/delete', async ({ page }) => {
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  await login(page)
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
  await expect(page.locator('.relationship-list')).toContainText('enrollments.student_id → students.student_id')
  await sql(page, 'SELECT * FROM students LIMIT 2;')
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(2)
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByRole('cell', { name: 'SELECT * FROM students LIMIT 2;', exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).click()
  await page.getByLabel('เลือกชุดข้อมูล', { exact: true }).selectOption('company')
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, 'SELECT count(*) AS total FROM employees;', { review: true })
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody')).toContainText('120')
  const modal = page.locator('.modal-card[role="dialog"]')
  await page.getByRole('button', { name: 'รีเซ็ต', exact: true }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'รีเซ็ตและนำเข้า' }).click()
  await expect(modal).toBeHidden()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'แชร์ SQL สาธารณะ', exact: true }).click()
  const share = page.locator('.share-link a')
  await expect(share).toBeVisible()
  const shareUrl = await share.getAttribute('href')
  await page.getByRole('button', { name: 'ลบ Playground', exact: true }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ลบ Playground' }).click()
  await expect(modal).toBeHidden()
  await expect(page.getByRole('button', { name: 'สร้าง Playground', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'ออกจากระบบ', exact: true }).click()
  await page.goto(shareUrl)
  await expect(page.locator('pre')).toContainText('SELECT count(*) AS total FROM employees;')
  expect(errors).toEqual([])
})

test('real local backend: sandbox denial preserves login and an invalid token redirects', async ({ page }) => {
  await login(page, 'student2@test.com')
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, 'DROP DATABASE playground;')
  await expect(page.locator('.error.message[role="alert"]')).toContainText('Security check failed')
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  // The malformed token exercises real authorizer rejection, not a mock response.
  await page.evaluate(() => sessionStorage.setItem('sqlpg_token', 'invalid-signature'))
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true })).toBeVisible()
})

test('real company data and all ten exercises fit a 390px phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByLabel('เลือกชุดข้อมูล', { exact: true }).selectOption('company')
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(page.locator('#exercises-panel li.exercise')).toHaveCount(10)
  await page.locator('#exercises-panel li.exercise').first().getByRole('button', { name: /^เริ่มทำข้อนี้/ }).click()
  await expect(page.getByRole('region', { name: 'โจทย์ที่กำลังทำ' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391)
})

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

test('sample SQL quotes user-created table names containing a double quote', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, 'CREATE TABLE "odd""table" (n int);', { review: true })
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, 'INSERT INTO "odd""table" VALUES (23);', { review: true })
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await group(page, 'พื้นที่ส่วนตัว').locator('details').filter({ hasText: 'odd"table' })
    .getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).click()
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody')).toContainText('23')
})

test('private dotted name and shared sample keep distinct ER positions and sample SQL', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  // Requires owner-installed shared samples in the disposable local fixture.
  await openGroup(page, 'ตัวอย่างกลาง: School')
  await expect(group(page, 'ตัวอย่างกลาง: School')).toContainText('sample_school.students')
  await sql(page, 'CREATE TABLE "sample_school.students" (id int PRIMARY KEY);', { review: true })
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await sql(page, 'INSERT INTO "sample_school.students" VALUES (99);', { review: true })
  const titles = page.locator('.er-title').filter({ hasText: /^sample_school\.students$/ })
  await expect(titles).toHaveCount(2)
  const positions = await titles.evaluateAll((nodes) => nodes.map((node) => node.parentElement.getAttribute('transform')))
  expect(new Set(positions).size).toBe(2)
  await openGroup(page, 'ตัวอย่างกลาง: School')
  const shared = group(page, 'ตัวอย่างกลาง: School').locator('details').filter({ hasText: 'sample_school.students' }).filter({ hasText: 'อ่านอย่างเดียว' })
  await shared.getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).click()
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(5)
  await openGroup(page, 'พื้นที่ส่วนตัว')
  const own = group(page, 'พื้นที่ส่วนตัว').locator('details').filter({ hasText: 'sample_school.students' }).filter({ hasNotText: 'อ่านอย่างเดียว' })
  await own.getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).click()
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(1)
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody')).toContainText('99')
})
