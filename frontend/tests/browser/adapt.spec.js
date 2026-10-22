import { test, expect } from '@playwright/test'

test.beforeEach(async ({ context, page }) => {
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    return url.hostname === '127.0.0.1' || (url.protocol === 'blob:' && url.pathname.startsWith('http://127.0.0.1:4173/')) ? route.continue() : route.abort()
  })
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
})

async function typeSql(page, sql) {
  await page.locator('.monaco-editor textarea.inputarea').focus()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.insertText(sql)
  // Monaco handles inserted text asynchronously; do not run the previous draft.
  await expect.poll(() => page.evaluate(expected =>
    sessionStorage.getItem('sqlpg_draft_' + sessionStorage.getItem('sqlpg_user_id')) === expected, sql)).toBe(true)
}

for (const width of [320, 390, 768, 1440]) {
  test(`History keeps complete SQL, metadata and reuse at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const sql = 'SELECT * FROM students LIMIT 2; -- ภาษาไทย 中文 😀 ' + 'long_identifier_'.repeat(16)
    await typeSql(page, sql)
    await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
    const modal = page.locator('.modal-card[role="dialog"]')
    await expect(modal).toBeVisible()
    await expect(modal.locator('#modal-desc')).toContainText('SQL')
    await modal.getByRole('button', { name: /ยืนยัน/ }).click()
    // The deliberately long/commented fixture exceeds the mock SQL grammar;
    // its ERROR history must still preserve every character for reuse.
    await expect(page.locator('.message[role="alert"]')).toContainText('Mock รองรับ')
    await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
    await typeSql(page, 'DROP DATABASE demo;')
    await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
    await expect(page.locator('.message[role="alert"]')).toContainText('Security check failed')
    await page.getByRole('link', { name: 'History', exact: true }).click()
    const table = page.getByRole('table', { name: 'ประวัติ Query', exact: true })
    await expect(table.getByRole('row')).toHaveCount(3)
    await expect(table.getByRole('columnheader')).toHaveCount(6)
    await expect(table.getByRole('cell', { name: 'BLOCKED', exact: true })).toHaveCount(1)
    const code = table.locator('code').filter({ hasText: sql })
    await expect(code).toHaveText(sql)
    if (width <= 600) {
      expect((await code.boundingBox()).width).toBeGreaterThan(width - 60)
      const reuse = table.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).last()
      const bounds = await reuse.boundingBox()
      expect(bounds.height).toBeGreaterThanOrEqual(44)
      expect(bounds.width).toBeGreaterThanOrEqual(44)
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: test.info().outputPath(`history-${width}.png`), fullPage: true })
    await table.getByRole('row').filter({ hasText: sql }).getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).click()
    await expect(page.locator('.monaco-editor .view-lines')).toContainText('long_identifier_')
  })
}

test.describe('touch and keyboard', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } })
  test('ER native pan and page scroll work; mobile controls have usable hit areas', async ({ page, context }) => {
    const graph = page.getByRole('region', { name: 'เลื่อนแผนภาพ ER', exact: true })
    await graph.focus()
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => graph.evaluate(e => e.scrollLeft)).toBeGreaterThan(0)
    await graph.evaluate(e => { e.scrollLeft = 0 })
    await graph.scrollIntoViewIfNeeded()
    const svg = await graph.locator('svg').boundingBox()
    const bounds = await graph.boundingBox()
    const x = bounds.x + bounds.width - 30
    const y = Math.max(30, Math.min(700, svg.y + 50))
    const cdp = await context.newCDPSession(page)
    async function swipe(dx, dy) {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y, id: 1 }] })
      for (let step = 1; step <= 8; step++) {
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x + dx * step / 8, y: y + dy * step / 8, id: 1 }] })
        await page.evaluate(() => new Promise(requestAnimationFrame))
      }
      // Hold the finger still before lifting: this tests dragging, not an unbounded fling.
      for (let step = 0; step < 8; step++) {
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x + dx, y: y + dy, id: 1 }] })
        await page.evaluate(() => new Promise(requestAnimationFrame))
      }
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    }
    await swipe(-180, 0)
    await expect.poll(() => graph.evaluate(e => e.scrollLeft)).toBeGreaterThan(40)
    const before = await page.evaluate(() => scrollY)
    // At the bottom of this short graph, swipe down to scroll the page upward.
    await swipe(0, 100)
    await expect.poll(() => page.evaluate(() => scrollY)).toBeLessThan(before)
    await cdp.detach()
    await page.getByRole('tab', { name: /โจทย์ฝึก/ }).tap()
    await expect(page.getByRole('tab', { name: /โจทย์ฝึก/ })).toHaveAttribute('aria-selected', 'true')
    await page.locator('#exercises-panel .exercise').first().getByRole('button', { name: /เริ่มทำข้อนี้/ }).tap()
    for (const selector of ['button', 'summary', 'label.inline', 'select', '.app-rail nav a']) {
      const small = await page.locator(selector).evaluateAll(elements => elements.filter(e => {
        const r = e.getBoundingClientRect()
        return r.width > 0 && r.height > 0 && !e.disabled && (r.width < 44 || r.height < 44)
      }).map(e => e.textContent))
      expect(small, selector).toEqual([])
    }
  })
})
