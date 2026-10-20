import { test, expect } from '@playwright/test'

async function login(page, email) {
  await page.goto('/login')
  await page.getByLabel('อีเมล').fill(email)
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page).toHaveURL(email.startsWith('admin') ? /\/admin$/ : /\/$/)
}

test('admin can view users and empty playgrounds on desktop and mobile', async ({ page }, testInfo) => {
  await login(page, 'admin@test.com')
  await expect(page.getByRole('heading', { name: 'Admin Dashboard' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'student1@test.com', exact: true })).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('admin-desktop.png'), fullPage: true })
  await page.getByRole('button', { name: 'Playgrounds', exact: true }).click()
  await expect(page.getByText('ไม่พบข้อมูล', { exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('heading', { name: 'Admin Dashboard' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('admin-mobile.png'), fullPage: true })
})

test('student cannot open admin and cannot grant itself access via sessionStorage', async ({ page }) => {
  await login(page, 'student1@test.com')
  await page.goto('/admin')
  await expect(page.getByRole('heading', { name: 'ไม่มีสิทธิ์เข้าถึง' })).toBeVisible()
  await page.evaluate(() => sessionStorage.setItem('sqlpg_role', 'admin'))
  await page.reload()
  await expect(page.getByRole('heading', { name: 'ไม่มีสิทธิ์เข้าถึง' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'admin@test.com', exact: true })).toHaveCount(0)
})

test('anonymous admin visit redirects to login', async ({ page }) => {
  await page.goto('/admin')
  await expect(page).toHaveURL(/\/login$/)
})

test('admin creates a student and duplicate email does not replace credentials', async ({ page }, testInfo) => {
  await login(page, 'admin@test.com')
  await expect(page.getByRole('cell', { name: 'student1@test.com', exact: true })).toBeVisible()
  await page.getByLabel('อีเมลผู้ใช้ใหม่').fill('new@example.com')
  await page.getByLabel('รหัสผ่านเริ่มต้น').fill('Example#2026')
  await page.getByRole('button', { name: 'สร้างผู้ใช้', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('สร้างบัญชี new@example.com สำเร็จ')
  await expect(page.getByLabel('รหัสผ่านเริ่มต้น')).toHaveValue('')
  await expect(page.getByRole('cell', { name: 'new@example.com', exact: true })).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('admin-create-success.png'), fullPage: true })
  await page.getByLabel('อีเมลผู้ใช้ใหม่').fill('new@example.com')
  await page.getByLabel('รหัสผ่านเริ่มต้น').fill('Other#2026')
  await page.getByRole('button', { name: 'สร้างผู้ใช้', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('อีเมลนี้มีบัญชีอยู่แล้ว')
  await expect(page.getByLabel('รหัสผ่านเริ่มต้น')).toHaveValue('')
  await page.screenshot({ path: testInfo.outputPath('admin-create.png'), fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('admin-create-mobile.png'), fullPage: true })
})
