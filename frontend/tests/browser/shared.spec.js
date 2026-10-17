import { test, expect } from '@playwright/test'

for (const width of [320, 1440]) {
  test(`public shared snapshot and missing-link recovery on production mock at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.addInitScript(() => localStorage.setItem('sqlpg_mock_shares_v2', JSON.stringify({
      'public-fixture': { title: 'SQL ไทย 中文 🧪 ' + 'X'.repeat(160), description: 'คำอธิบาย'.repeat(80), dataset_id: 'school', sql: 'SELECT 1;' },
    })))
    await page.goto('/share/public-fixture')
    await expect(page.locator('pre')).toHaveText('SELECT 1;')
    await expect(page.getByRole('status')).toHaveText('โหลด SQL ที่แชร์แล้ว')
    expect(await page.evaluate(() => sessionStorage.getItem('sqlpg_token'))).toBeNull()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.goto('/share/missing-fixture')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('SQL ที่แชร์')
    await expect(page.getByRole('alert')).toContainText('ไม่พบ SQL ที่แชร์')
    await expect(page.locator('pre')).toHaveCount(0)
    await page.getByRole('link', { name: 'เข้าสู่ระบบเพื่อลองรัน' }).click()
    await expect(page).toHaveURL(/\/login$/)
  })
}
