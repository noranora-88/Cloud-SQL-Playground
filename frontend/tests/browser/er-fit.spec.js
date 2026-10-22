import { test, expect } from '@playwright/test'

const canvas = (page) => page.getByRole('region', { name: 'เลื่อนแผนภาพ ER', exact: true })
const overview = (page) => page.getByRole('button', { name: 'ภาพรวม', exact: true })
const fits = (page) => canvas(page).evaluate((element) => ({
  horizontal: element.scrollWidth <= element.clientWidth + 1,
  vertical: element.scrollHeight <= element.clientHeight + 1,
}))

async function start(page) {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(canvas(page)).toBeVisible()
}

for (const width of [320, 737, 1280]) {
  test(`overview fits the actual canvas at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 850 })
    await start(page)
    await overview(page).click()
    await expect(overview(page)).toHaveAttribute('aria-pressed', 'true')
    await expect.poll(() => fits(page)).toEqual({ horizontal: true, vertical: true })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: info.outputPath(`er-fit-${width}.png`), fullPage: true })
  })
}

test('fit follows resize and expansion; manual zoom restores independent panning', async ({ page }) => {
  await page.setViewportSize({ width: 737, height: 850 })
  await start(page)
  await overview(page).click()
  for (const width of [1280, 390, 1440]) {
    await page.setViewportSize({ width, height: 850 })
    await expect.poll(() => fits(page)).toEqual({ horizontal: true, vertical: true })
  }
  await page.getByRole('button', { name: 'ขยายพื้นที่ ER', exact: true }).click()
  await expect.poll(() => fits(page)).toEqual({ horizontal: true, vertical: true })
  await page.getByRole('button', { name: 'ย่อพื้นที่ ER', exact: true }).click()
  await expect.poll(() => fits(page)).toEqual({ horizontal: true, vertical: true })
  await page.setViewportSize({ width: 737, height: 850 })
  await page.getByRole('button', { name: '100%', exact: true }).click()
  await expect(overview(page)).toHaveAttribute('aria-pressed', 'false')
  const image = page.getByRole('img', { name: /ER diagram/ })
  const naturalWidth = await image.evaluate((svg) => svg.viewBox.baseVal.width)
  expect(Math.round((await image.boundingBox()).width)).toBe(naturalWidth)
  await canvas(page).focus()
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => canvas(page).evaluate((element) => element.scrollLeft)).toBeGreaterThan(0)
  await overview(page).click()
  await expect.poll(() => canvas(page).evaluate((element) => element.scrollLeft)).toBe(0)
  await expect.poll(() => fits(page)).toEqual({ horizontal: true, vertical: true })
})

test('overview fits fourteen synthetic tables in width and height', async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 850 })
  await page.goto('/tests/browser/fixtures/er-fit.html')
  await expect(page.locator('.er-table')).toHaveCount(14)
  await overview(page).click()
  await expect.poll(() => fits(page)).toEqual({ horizontal: true, vertical: true })
  await page.screenshot({ path: info.outputPath('synthetic-14-tables.png'), fullPage: true })
})

for (const width of [390, 1280]) {
  test(`query, History reuse and public share remain usable at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 850 })
    await start(page)
    await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
    await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(3)
    await page.getByRole('link', { name: 'History', exact: true }).click()
    await expect(page.getByRole('cell', { name: 'SELECT * FROM students LIMIT 5;', exact: true })).toBeVisible()
    await page.screenshot({ path: info.outputPath(`history-${width}.png`), fullPage: true })
    await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).click()
    await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toHaveCount(0)
    await expect(page.locator('.monaco-editor .view-lines')).toContainText('SELECT * FROM students LIMIT 5;')
    await page.getByRole('button', { name: 'แชร์ SQL สาธารณะ', exact: true }).click()
    const link = page.locator('.share-link a')
    await expect(link).toBeVisible()
    const url = await link.getAttribute('href')
    await page.getByRole('button', { name: 'ออกจากระบบ', exact: true }).click()
    await page.goto(url)
    await expect(page.locator('pre')).toHaveText('SELECT * FROM students LIMIT 5;')
    await expect(page.getByRole('status')).toHaveText('โหลด SQL ที่แชร์แล้ว')
    expect(await page.evaluate(() => sessionStorage.getItem('sqlpg_token'))).toBeNull()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: info.outputPath(`share-${width}.png`), fullPage: true })
  })
}
