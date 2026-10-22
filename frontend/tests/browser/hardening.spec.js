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
  await expect(page.getByRole('heading', { name: 'SQL Editor', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
})

test('keyboard users can escape Monaco in both directions and skip navigation', async ({ page }) => {
  const editor = page.locator('.monaco-editor textarea.inputarea')
  await expect(editor).toHaveAccessibleName(/Ctrl\+M/)
  await editor.focus()
  await page.keyboard.press('Control+m')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeFocused()
  await editor.focus()
  await page.keyboard.press('Shift+Tab')
  expect(await page.evaluate(() => Boolean(document.activeElement.closest('.monaco-editor')))).toBe(false)
  const skip = page.getByRole('link', { name: 'ข้ามไปเนื้อหาหลัก' })
  await skip.focus()
  await expect(skip).toBeInViewport()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await skip.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
})

test('query completion updates a persistent polite status without moving focus', async ({ page }) => {
  const status = page.locator('[role="status"][aria-live="polite"]')
  await expect(status).toHaveCount(1)
  await status.evaluate(element => { window.originalStatus = element })
  const editor = page.locator('.monaco-editor textarea.inputarea')
  await editor.focus()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.insertText('SELECT * FROM students LIMIT 2;')
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.keyboard.press('ControlOrMeta+Enter')
    await expect(status).toContainText('รัน SQL สำเร็จ')
    await expect(status).toContainText('2 แถว')
    await expect(status).toHaveAttribute('aria-atomic', 'true')
    expect(await status.evaluate(element => element === window.originalStatus)).toBe(true)
    await expect(editor).toBeFocused()
    await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  }
  await expect(page.getByRole('timer')).toHaveAttribute('aria-live', 'off')
})

test('form boundaries and keyboard focus contrast remain visible on light and dark surfaces', async ({ page }) => {
  const ratio = (a, b) => {
    const luminance = rgb => {
      const linear = rgb.match(/\d+/g).slice(0, 3).map(Number).map(n => {
        const c = n / 255
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
      })
      return linear[0] * .2126 + linear[1] * .7152 + linear[2] * .0722
    }
    const values = [luminance(a), luminance(b)].sort((x, y) => y - x)
    return (values[0] + .05) / (values[1] + .05)
  }
  const select = page.getByLabel('เลือกชุดข้อมูล', { exact: true })
  const border = await select.evaluate(e => getComputedStyle(e).borderColor)
  expect(ratio(border, 'rgb(255, 255, 255)')).toBeGreaterThanOrEqual(3)
  expect(ratio(border, 'rgb(244, 246, 250)')).toBeGreaterThanOrEqual(3)
  await select.focus()
  expect(ratio(await select.evaluate(e => getComputedStyle(e).outlineColor), 'rgb(244, 246, 250)')).toBeGreaterThanOrEqual(3)
  const nav = page.getByRole('link', { name: 'Editor', exact: true })
  await nav.focus()
  const colors = await nav.evaluate(e => ({ ring: getComputedStyle(e).outlineColor, surface: getComputedStyle(e.closest('.quiet-nav') || e.closest('.topbar')).backgroundColor }))
  expect(ratio(colors.ring, colors.surface)).toBeGreaterThanOrEqual(3)
})
