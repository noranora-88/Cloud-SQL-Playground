import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test.beforeEach(async ({ context }) => {
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    return url.hostname === '127.0.0.1' || url.protocol === 'blob:' ? route.continue() : route.abort()
  })
})

async function login(page) {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
}

async function typeSql(page, sql) {
  const editor = page.locator('.monaco-editor textarea.inputarea')
  await editor.focus()
  await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.insertText(sql)
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab')?.replace(/\r\n/g, '\n'))).toBe(sql)
}

async function download(page, name) {
  const pending = page.waitForEvent('download')
  await page.getByRole('button', { name, exact: true }).click()
  const file = await pending
  return { filename: file.suggestedFilename(), text: await readFile(await file.path(), 'utf8') }
}

test('SQL download preserves an unrun Thai draft without a playground and disables empty input', async ({ page }) => {
  await login(page)
  await expect(page.getByRole('button', { name: 'Export JSON', exact: true })).toBeDisabled()
  const sql = "-- งานที่ยังไม่ได้รัน\nSELECT 'สวัสดี' AS greeting;"
  await typeSql(page, sql)
  // Monaco follows the platform's line endings; the file must preserve the actual draft.
  const draft = await page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
  expect(await download(page, 'Download SQL')).toEqual({ filename: 'query.sql', text: draft })
  await expect(page.getByRole('button', { name: 'สร้าง Playground', exact: true })).toBeEnabled()
  await expect(page.locator('.monaco-editor')).toContainText('สวัสดี')
  await typeSql(page, '   ')
  await expect(page.getByRole('button', { name: 'Download SQL', exact: true })).toBeDisabled()
})

for (const width of [320, 1440]) {
  test(`JSON download preserves displayed Thai rows and exports do not execute SQL at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await login(page)
    await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
    await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
    await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
    await expect(page.getByRole('cell', { name: 'ชัย นักเรียน', exact: true })).toBeVisible()
    const workspace = () => page.evaluate(() => sessionStorage.getItem('sqlpg_mock_workspaces_v2'))
    const before = await workspace()
    const json = await download(page, 'Export JSON')
    expect(json.filename).toBe('result.json')
    expect(JSON.parse(json.text)).toEqual({
      columns: ['id', 'name'], rows: [[1, 'Anan'], [2, 'Benja'], [3, 'ชัย นักเรียน']],
      row_count: 3, truncated: false, total_rows: 3,
    })
    await download(page, 'Download SQL')
    expect(await workspace()).toBe(before)
    await expect(page.getByRole('button', { name: 'Export CSV', exact: true })).toBeEnabled()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    await page.getByRole('button', { name: 'Download SQL', exact: true }).scrollIntoViewIfNeeded()
    await page.screenshot({ path: `../../ux-exports-${width}.png`, fullPage: true })
    await typeSql(page, 'SELECT * FROM students LIMIT 0;')
    await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
    await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(0)
    const empty = JSON.parse((await download(page, 'Export JSON')).text)
    expect(empty.rows).toEqual([])
    expect(empty.row_count).toBe(0)
  })
}
