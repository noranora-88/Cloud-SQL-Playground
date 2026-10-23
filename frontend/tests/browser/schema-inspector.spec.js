import { test, expect } from '@playwright/test'

test.beforeEach(async ({ context }) => {
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    const localBlob = url.protocol === 'blob:' && url.pathname.startsWith('http://127.0.0.1:4173/')
    return url.hostname === '127.0.0.1' || localBlob ? route.continue() : route.abort()
  })
})

async function loginAndProvision(page) {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
}

test('clicking a table in ER diagram highlights the table in inspector with foreign key details', async ({ page }) => {
  await loginAndProvision(page)

  // Switch to ER diagram
  await page.getByRole('tab', { name: 'ER diagram', exact: true }).click()
  const svg = page.locator('svg[aria-label="ER diagram แสดงตาราง คอลัมน์ และความสัมพันธ์"]')
  await expect(svg).toBeVisible()
  // The diagram also lists shared sample tables with the same names; show only the private ones.
  await page.getByRole('tab', { name: /^ตารางส่วนตัว/ }).click()

  // Click on enrollments table in ER diagram
  const enrollmentsNode = svg.locator('g.er-table').filter({ hasText: 'enrollments' })
  await expect(enrollmentsNode).toBeVisible()
  await enrollmentsNode.click()

  // ER node shows selected state
  await expect(enrollmentsNode).toHaveAttribute('aria-pressed', 'true')
  await expect(enrollmentsNode).toContainText('enrollments (เลือกอยู่)')

  // Inspector in sidebar reveals the selection and displays FK relationship
  const inspector = page.locator('.table-explorer')
  await expect(inspector).toContainText('● เลือกจาก ER')
  await expect(inspector).toContainText('student_id')
  await expect(inspector).toContainText('→ students(id)')

  // Copy table name without touching SQL in the editor
  const enrollmentsDetails = page.locator('.table-explorer details').filter({ hasText: 'enrollments' })
  await enrollmentsDetails.getByRole('button', { name: 'คัดลอกชื่อ' }).click()
  await expect(page.locator('.ok.message')).toContainText('enrollments')

  // Copy column name without touching SQL
  await enrollmentsDetails.locator('li').filter({ hasText: 'student_id' }).getByRole('button', { name: 'คัดลอก' }).click()
  await expect(page.locator('.ok.message')).toContainText('student_id')

  // The editor SQL draft is preserved
  const draft = await page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
  expect(draft).toBe('SELECT * FROM students LIMIT 5;')
})

test('keyboard navigation selects ER tables with Enter and toggles selection', async ({ page }) => {
  await loginAndProvision(page)

  await page.getByRole('tab', { name: 'ER diagram', exact: true }).click()
  await page.getByRole('tab', { name: /^ตารางส่วนตัว/ }).click()
  const studentsNode = page.locator('svg g.er-table').filter({ hasText: 'students' })

  // Focus and press Enter
  await studentsNode.focus()
  await page.keyboard.press('Enter')
  await expect(studentsNode).toHaveAttribute('aria-pressed', 'true')

  // Press Enter again to toggle off
  await page.keyboard.press('Enter')
  await expect(studentsNode).toHaveAttribute('aria-pressed', 'false')
})

test('inspector and copy buttons fit within 320px mobile viewport without horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await loginAndProvision(page)

  const inspector = page.locator('.table-explorer')
  await expect(inspector).toBeVisible()
  await inspector.locator('summary').first().click()
  await expect(inspector.getByText('students').first()).toBeVisible()

  // Verify no page horizontal overflow
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= 320)).toBe(true)
})
