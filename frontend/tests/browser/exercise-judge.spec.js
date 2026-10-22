import { test, expect } from '@playwright/test'

test.beforeEach(async ({ context }) => {
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    const localBlob = url.protocol === 'blob:' && url.pathname.startsWith('http://127.0.0.1:4173/')
    return url.hostname === '127.0.0.1' || localBlob ? route.continue() : route.abort()
  })
})

async function login(page) {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'สร้าง Playground', exact: true })).toBeEnabled()
}

async function provision(page) {
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
}

async function typeSql(page, sql) {
  const editor = page.locator('.monaco-editor textarea.inputarea')
  await editor.waitFor({ state: 'visible' })
  await editor.focus()
  await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.insertText(sql)
  await expect.poll(() => page.evaluate((expected) => {
    return sessionStorage.getItem('sqlpg_draft_' + sessionStorage.getItem('sqlpg_user_id')) === expected
  }, sql)).toBe(true)
}

test('judge shows correct verdict when query produces expected result set', async ({ page }) => {
  await login(page)
  await provision(page)

  // Start school-03 (JOIN exercise)
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const exercise3 = page.locator('li.exercise').filter({ hasText: 'นักศึกษาคู่กับวิชา' })
  await exercise3.getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()

  // Run the solution
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()

  // Verdict displays correct status and rows are visible in results table
  const verdict = page.locator('#results-panel [role="status"]')
  await expect(verdict).toBeVisible()
  await expect(verdict).toContainText('คำตอบถูกต้อง! ผลลัพธ์ตรงกับที่โจทย์ต้องการ')
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(2)
})

test('judge shows incorrect verdict when query output does not match expected', async ({ page }) => {
  await login(page)
  await provision(page)

  // Start school-03 but run a different query
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const exercise3 = page.locator('li.exercise').filter({ hasText: 'นักศึกษาคู่กับวิชา' })
  await exercise3.getByRole('button', { name: /^เริ่มทำข้อนี้/ }).click()

  await typeSql(page, 'SELECT 1;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()

  // Verdict displays incorrect status
  const verdict = page.locator('#results-panel [role="status"]')
  await expect(verdict).toBeVisible()
  await expect(verdict).toContainText('คอลัมน์ไม่ครบตามที่โจทย์ต้องการ')
})

test('judge renders runtime error verdict and keeps generic alert when query fails execution', async ({ page }) => {
  await login(page)
  await provision(page)

  // Start school-03 and run invalid query that throws a mock / SQL error
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const exercise3 = page.locator('li.exercise').filter({ hasText: 'นักศึกษาคู่กับวิชา' })
  await exercise3.getByRole('button', { name: /^เริ่มทำข้อนี้/ }).click()

  // Query unsupported by mock or invalid syntax
  await typeSql(page, 'SELECT invalid_syntax_error;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()

  // Generic error alert is rendered above the workbench
  const errorAlert = page.locator('.error.message[role="alert"]')
  await expect(errorAlert).toBeVisible()

  // Results panel shows runtime error verdict and NO query results region
  const verdict = page.locator('#results-panel [role="status"]')
  await expect(verdict).toBeVisible()
  await expect(verdict).toContainText('คำสั่งมีข้อผิดพลาด (Runtime Error)')
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toHaveCount(0)

  // Stale verdict is cleared as soon as user types new SQL
  await typeSql(page, 'SELECT * FROM students LIMIT 1;')
  await expect(verdict).not.toContainText('คำสั่งมีข้อผิดพลาด (Runtime Error)')
  await expect(verdict).toContainText('กดรัน SQL เพื่อตรวจคำตอบของโจทย์นี้')
})
