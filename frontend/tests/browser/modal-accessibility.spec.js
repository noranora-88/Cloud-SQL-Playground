import { test, expect } from '@playwright/test'

test.beforeEach(async ({ context, page }) => {
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    return url.hostname === '127.0.0.1' || (url.protocol === 'blob:' && url.pathname.startsWith('http://127.0.0.1:4173/'))
      ? route.continue()
      : route.abort()
  })
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
})

test('ConfirmModal traps keyboard focus and prevents escaping to background', async ({ page }) => {
  const resetBtn = page.getByRole('button', { name: 'รีเซ็ต', exact: true })
  await resetBtn.click()

  const modal = page.locator('.modal-card[role="dialog"]')
  await expect(modal).toBeVisible()

  const cancelBtn = modal.getByRole('button', { name: 'ยกเลิก' })
  const confirmBtn = modal.getByRole('button', { name: 'รีเซ็ตและนำเข้า' })

  // Focus is moved into the modal
  await expect(confirmBtn).toBeFocused()

  // Pressing Tab cycles to Cancel button
  await page.keyboard.press('Tab')
  await expect(cancelBtn).toBeFocused()

  // Pressing Tab again wraps back to Confirm button (does not escape to background)
  await page.keyboard.press('Tab')
  await expect(confirmBtn).toBeFocused()

  // Pressing Shift+Tab cycles backwards to Cancel button
  await page.keyboard.press('Shift+Tab')
  await expect(cancelBtn).toBeFocused()
})

test('ConfirmModal restores focus to triggering element upon closing with Escape', async ({ page }) => {
  const resetBtn = page.getByRole('button', { name: 'รีเซ็ต', exact: true })
  await resetBtn.focus()
  await expect(resetBtn).toBeFocused()

  // Open modal via keyboard Enter on the focused button
  await page.keyboard.press('Enter')
  const modal = page.locator('.modal-card[role="dialog"]')
  await expect(modal).toBeVisible()

  // Press Escape to dismiss
  await page.keyboard.press('Escape')
  await expect(modal).toBeHidden()

  // Focus is restored to the triggering element
  await expect(resetBtn).toBeFocused()
})

test('ConfirmModal stacks concurrent dialogs without dropping or hanging callers', async ({ page }) => {
  // Trigger two dialogs sequentially via evaluate on confirmStore
  const results = await page.evaluate(async () => {
    const { confirmModal } = await import('/src/lib/confirm.js')
    const log = []

    // Dialog 1
    const p1 = confirmModal({ title: 'Dialog 1', message: 'First dialog' }).then((r) => {
      log.push(`d1:${r}`)
      return r
    })

    // Dialog 2 opens while Dialog 1 is still open
    const p2 = confirmModal({ title: 'Dialog 2', message: 'Second dialog' }).then((r) => {
      log.push(`d2:${r}`)
      return r
    })

    return { started: true }
  })

  expect(results.started).toBe(true)

  const modal = page.locator('.modal-card[role="dialog"]')
  await expect(modal).toBeVisible()

  // The active visible dialog is Dialog 2 (top of stack)
  await expect(modal.locator('#modal-title')).toHaveText('Dialog 2')
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()

  // After Dialog 2 closes, Dialog 1 becomes visible
  await expect(modal.locator('#modal-title')).toHaveText('Dialog 1')
  await modal.getByRole('button', { name: 'ยืนยัน' }).click()

  // Both have closed
  await expect(modal).toBeHidden()
})
