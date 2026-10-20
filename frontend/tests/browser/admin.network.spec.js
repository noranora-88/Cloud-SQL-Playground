import { test, expect } from '@playwright/test'

test('pagination retries the same cursor and revocation clears privileged data', async ({ page }) => {
  let secondPageCalls = 0
  let revoked = false
  await page.addInitScript(() => {
    sessionStorage.setItem('sqlpg_token', 'test-token')
    sessionStorage.setItem('sqlpg_user_id', '0123456789ab')
    sessionStorage.setItem('sqlpg_role', 'admin')
  })
  await page.route('https://admin-test.invalid/**', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: {
      'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': 'GET,OPTIONS',
    } })
    const headers = { 'access-control-allow-origin': '*', 'content-type': 'application/json' }
    if (revoked) return route.fulfill({ status: 403, headers, json: { error: { code: 'FORBIDDEN', message: 'Admin only' } } })
    if (new URL(route.request().url()).searchParams.has('cursor')) {
      secondPageCalls++
      if (secondPageCalls === 1) return route.fulfill({ status: 500, headers, json: { error: { message: 'Temporary error' } } })
      return route.fulfill({ headers, json: { items: [{ email: 'second@test.com', user_id: 'abcdef012345', role: 'student' }], next_cursor: null } })
    }
    return route.fulfill({ headers, json: { items: [{ email: 'first@test.com', user_id: '0123456789ab', role: 'admin' }], next_cursor: 'next-page' } })
  })
  await page.goto('/admin')
  await expect(page.getByRole('cell', { name: 'first@test.com' })).toBeVisible()
  await page.getByRole('button', { name: 'โหลดหน้าถัดไป' }).click()
  await expect(page.getByRole('alert')).toContainText('Temporary error')
  await page.getByRole('button', { name: 'ลองอีกครั้ง' }).click()
  await expect(page.getByRole('cell', { name: 'second@test.com' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'first@test.com' })).toBeVisible()
  expect(secondPageCalls).toBe(2)
  revoked = true
  await page.getByRole('button', { name: 'รีเฟรชข้อมูล' }).click()
  await expect(page.getByRole('heading', { name: 'ไม่มีสิทธิ์เข้าถึง' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'first@test.com' })).toHaveCount(0)
})
