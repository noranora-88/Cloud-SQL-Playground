import { test, expect } from '@playwright/test'

const key = 'sqlpg_draft_0123456789ab'
const historical = 'SELECT * FROM students LIMIT 5;'
const original = 'SELECT name FROM students WHERE id = 2; -- ร่างเดิม🙂'
const edited = 'SELECT * FROM students LIMIT 2; -- แก้จากประวัติ'
const restoreName = 'คืนร่างก่อนใช้ประวัติ'

test.beforeEach(async ({ context, page }) => {
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort())
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
})

const draft = page => page.evaluate(key => sessionStorage.getItem(key), key)
async function typeSql(page, text) {
  await page.locator('.monaco-editor textarea.inputarea').focus()
  await page.keyboard.press('ControlOrMeta+A')
  if (text) await page.keyboard.insertText(text)
  else await page.keyboard.press('Backspace')
  await expect.poll(() => draft(page)).toBe(text)
}
async function history(page) {
  await page.getByRole('link', { name: /History/ }).click()
  await expect(page.getByRole('heading', { name: 'ประวัติ Query' })).toBeVisible()
}

test('History keeps the prior draft through repeat reuse, reload and keyboard restore with Undo', async ({ page }) => {
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toBeVisible()
  await typeSql(page, original)
  await history(page)
  await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).first().click()
  await expect.poll(() => draft(page)).toBe(historical)
  const restore = page.getByRole('button', { name: restoreName, exact: true })
  await expect(restore).toBeVisible()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toHaveCount(0)
  await typeSql(page, edited)
  await page.reload()
  await expect.poll(() => draft(page)).toBe(edited)
  await expect(restore).toBeVisible()
  await history(page)
  await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).first().click()
  await expect.poll(() => draft(page)).toBe(historical)
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await page.setViewportSize({ width: 1280, height: 720 })
  await restore.scrollIntoViewIfNeeded()
  await page.screenshot({ path: test.info().outputPath('history-restore-desktop.png') })
  await page.setViewportSize({ width: 320, height: 800 })
  await restore.scrollIntoViewIfNeeded()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: test.info().outputPath('history-restore-mobile.png') })
  await restore.focus()
  await page.keyboard.press('Enter')
  await expect.poll(() => draft(page)).toBe(original)
  await expect(restore).toHaveCount(0)
  await expect(page.locator('.monaco-editor textarea.inputarea')).toBeFocused()
  await page.keyboard.press('ControlOrMeta+Z')
  await expect.poll(() => draft(page)).toBe(historical)
  await page.keyboard.press('ControlOrMeta+Shift+Z')
  await expect.poll(() => draft(page)).toBe(original)
  await page.reload()
  await expect.poll(() => draft(page)).toBe(original)
  await expect(restore).toHaveCount(0)
})

test('identical History SQL does not create a redundant recovery draft', async ({ page }) => {
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toBeVisible()
  await history(page)
  await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).first().click()
  await expect.poll(() => draft(page)).toBe(historical)
  await expect(page.getByRole('button', { name: restoreName, exact: true })).toHaveCount(0)
})

test('empty draft remains recoverable when backup storage is full', async ({ page }) => {
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toBeVisible()
  await page.evaluate(() => {
    const set = Storage.prototype.setItem
    Storage.prototype.setItem = function (key, value) {
      if (key.endsWith('_history_backup')) throw new DOMException('Full', 'QuotaExceededError')
      return set.call(this, key, value)
    }
  })
  await typeSql(page, '')
  await history(page)
  await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).first().click()
  await expect(page.getByText('เก็บร่างไว้ในแท็บไม่ได้ คืนร่างก่อนเปลี่ยนหน้าหรือโหลดใหม่', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: restoreName, exact: true }).click()
  await expect.poll(() => draft(page)).toBe('')
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeDisabled()
})
