import { test, expect } from '@playwright/test'

test.beforeEach(async ({ context }) => {
  await context.route('**/*', route => {
    const u = new URL(route.request().url())
    return u.hostname === '127.0.0.1' || u.protocol === 'blob:' ? route.continue() : route.abort()
  })
})
async function start(page) {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  const create = page.getByRole('button', { name: 'สร้าง Playground', exact: true })
  await expect(create).toBeEnabled(); await create.click()
  const button = page.getByRole('button', { name: 'นำเข้า', exact: true })
  await expect(button).toBeEnabled(); await button.click()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
  // The ER diagram already shows shared sample tables before the import, so wait for the import itself.
  await expect(page.locator('#dataset-current')).toHaveText('ตารางส่วนตัวครบชุด: School')
}
const workspace = page => page.evaluate(() => JSON.parse(sessionStorage.getItem('sqlpg_mock_workspaces_v2'))['0123456789ab'])

test('hiding the countdown stops visual updates but preserves idle warnings and server deadline', async ({ page }) => {
  await page.clock.install()
  await start(page)
  const before = await workspace(page)
  await page.getByRole('button', { name: 'ซ่อนเวลานับถอยหลัง', exact: true }).click()
  await expect(page.getByRole('timer')).toHaveText('••:••')
  await page.clock.fastForward(1501 * 1000)
  await expect(page.getByRole('button', { name: 'ต่อเวลา Playground', exact: true })).toBeVisible()
  expect((await workspace(page)).session.last_active_at).toBe(before.session.last_active_at)
  await page.getByRole('button', { name: 'แสดงเวลานับถอยหลัง', exact: true }).press('Enter')
  await expect(page.getByRole('timer')).toContainText(/^4:/)
})

test('cancelled SQL review sends no query; confirmation submits the reviewed draft once', async ({ page }) => {
  await start(page)
  const editor = page.locator('.monaco-editor textarea.inputarea')
  await editor.focus(); await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.insertText('DELETE FROM students;')
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))).toBe('DELETE FROM students;')
  const before = await workspace(page)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  const modal = page.locator('.modal-card[role="dialog"]')
  await expect(modal).toBeVisible()
  expect(await modal.locator('#modal-desc').textContent()).toContain('ตรวจคำสั่ง SQL')
  await modal.getByRole('button', { name: 'กลับไปแก้ไข' }).click()
  await expect(modal).toBeHidden()
  expect((await workspace(page)).history).toEqual(before.history)

  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ยืนยันรัน SQL' }).click()
  await expect(modal).toBeHidden()
  // MOCK intentionally rejects DELETE; its recorded attempt proves one submission.
  await expect(page.locator('.message[role="alert"]')).toContainText('Mock รองรับ')
  expect((await workspace(page)).history).toHaveLength(before.history.length + 1)
})

test('reimporting an existing dataset confirms replacement and cancellation preserves it', async ({ page }) => {
  await page.clock.install()
  await start(page)
  const before = await workspace(page)
  const button = page.getByRole('button', { name: 'นำเข้า', exact: true })
  await button.click()
  const modal = page.locator('.modal-card[role="dialog"]')
  await expect(modal).toBeVisible()
  expect(await modal.locator('#modal-desc').textContent()).toContain('ข้อมูลที่แก้ไว้จะหาย')
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()
  await expect(modal).toBeHidden()
  await expect(button).toBeEnabled()
  expect(await workspace(page)).toEqual(before)

  await page.clock.fastForward(1100)
  await button.click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'นำเข้าและแทนที่' }).click()
  await expect(modal).toBeHidden()
  await expect.poll(async () => (await workspace(page)).session.last_active_at).toBeGreaterThan(before.session.last_active_at)
})
