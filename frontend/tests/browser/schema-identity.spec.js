import { test, expect } from '@playwright/test'

test('keyboard focus remains visible before selecting an ER table', async ({ page }) => {
  await page.goto('/tests/browser/fixtures/er-selection.html')
  const nodes = page.locator('g.er-table')
  await nodes.first().focus()
  await page.keyboard.press('Tab')
  await expect(nodes.nth(1)).toBeFocused()
  const indicator = await nodes.nth(1).evaluate(el => {
    const style = getComputedStyle(el)
    return { visible: el.matches(':focus-visible'), outline: style.outlineStyle, width: parseFloat(style.outlineWidth) }
  })
  expect(indicator.visible).toBe(true)
  expect(indicator.outline).not.toBe('none')
  expect(indicator.width).toBeGreaterThan(0)
  await expect(page.locator('g.er-table[aria-pressed="true"]')).toHaveCount(0)
})

test('schema identity separates colliding display names and their foreign-key highlights', async ({ page }) => {
  await page.goto('/tests/browser/fixtures/er-selection.html')
  const own = page.getByRole('button', { name: 'เลือกตาราง sample_school.students (user_demo)', exact: true })
  const shared = page.getByRole('button', { name: 'เลือกตาราง sample_school.students (sample_school)', exact: true })
  await shared.click()
  await expect(shared).toHaveAttribute('aria-pressed', 'true')
  await expect(own).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.fk-edge[style]')).toHaveCount(0)
  await own.click()
  await expect(own).toHaveAttribute('aria-pressed', 'true')
  await expect(shared).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('g.er-table[aria-pressed="true"]')).toHaveCount(1)
  await expect(page.locator('.fk-edge[style]')).toHaveCount(1)
})
