import { test, expect } from '@playwright/test'

const apiPattern = '**/fixture-api/api/playground/share?*'
const snapshot = { title: 'SQL ภาษาไทย 中文 🧪', description: 'คำอธิบาย'.repeat(70), dataset_id: 'school', sql: 'SELECT 1;' }
const fulfill = (route, status = 200, body = snapshot) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })

test.beforeEach(async ({ context }) => {
  await context.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort())
})

for (const width of [1440, 390]) {
  test(`public share has stable loading, success and error structure at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const pending = []
    await page.route(apiPattern, route => { pending.push(route) })
    await page.goto('/share/demo')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('SQL ที่แชร์')
    await expect(page.getByRole('status')).toContainText('กำลังโหลด SQL')
    await expect.poll(() => pending.length).toBeGreaterThan(0)
    await page.screenshot({ path: test.info().outputPath(`shared-pending-${width}.png`), fullPage: true })
    for (const route of pending.splice(0)) await fulfill(route, 200, { ...snapshot, title: snapshot.title + 'X'.repeat(150) })
    await expect(page.locator('pre')).toHaveText(snapshot.sql)
    await expect(page.getByRole('status')).toHaveText('โหลด SQL ที่แชร์แล้ว')
    expect(await page.evaluate(() => sessionStorage.getItem('sqlpg_token'))).toBeNull()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: test.info().outputPath(`shared-success-${width}.png`), fullPage: true })
    await page.unroute(apiPattern)
    await page.route(apiPattern, route => fulfill(route, 404, { error: 'Internal detail must not be shown' }))
    await page.goto('/share/missing')
    await expect(page.getByRole('alert')).toContainText('ไม่พบ SQL ที่แชร์')
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('SQL ที่แชร์')
    await expect(page.getByRole('button', { name: 'ลองโหลดอีกครั้ง' })).toHaveCount(0)
    await expect(page.locator('pre')).toHaveCount(0)
    await expect(page.getByRole('main')).not.toContainText('Internal detail')
    await page.screenshot({ path: test.info().outputPath(`shared-missing-${width}.png`), fullPage: true })
    await page.getByRole('link', { name: 'เข้าสู่ระบบเพื่อลองรัน' }).click()
    await expect(page).toHaveURL(/\/login$/)
  })
}

for (const [status, message, retry] of [
  [401, 'ไม่สามารถเปิด SQL', false], [403, 'ไม่สามารถเปิด SQL', false],
  [429, 'มีคำขอมากเกินไป', true], [500, 'ตรวจสอบการเชื่อมต่อ', true],
]) {
  test(`public share explains HTTP ${status} with appropriate recovery`, async ({ page }) => {
    await page.route(apiPattern, route => fulfill(route, status, { message: 'Forbidden', error: 'server diagnostic' }))
    await page.goto('/share/demo')
    await expect(page.getByRole('alert')).toContainText(message)
    await expect(page.getByRole('button', { name: 'ลองโหลดอีกครั้ง' })).toHaveCount(retry ? 1 : 0)
    await expect(page).toHaveURL(/\/share\/demo$/)
  })
}

test('offline failure can be retried by keyboard without login or stale error', async ({ page }) => {
  await page.route(apiPattern, route => route.abort('internetdisconnected'))
  await page.goto('/share/demo')
  await expect(page.getByRole('alert')).toContainText('ตรวจสอบการเชื่อมต่อ')
  await page.unroute(apiPattern)
  await page.route(apiPattern, route => fulfill(route))
  const retry = page.getByRole('button', { name: 'ลองโหลดอีกครั้ง' })
  await retry.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(snapshot.title)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByRole('button')).toHaveCount(0)
})

test('timeout ends loading and late original response cannot overwrite retry', async ({ page }) => {
  await page.clock.install()
  const pending = []
  await page.route(apiPattern, route => { pending.push(route) })
  await page.goto('/share/slow')
  await expect.poll(() => pending.length).toBeGreaterThan(0)
  await page.clock.fastForward(15001)
  await expect(page.getByRole('alert')).toContainText('นานเกินไป')
  const old = pending.splice(0)
  await page.getByRole('button', { name: 'ลองโหลดอีกครั้ง' }).click()
  await expect(page.getByRole('status')).toContainText('กำลังโหลด')
  await expect.poll(() => pending.length).toBeGreaterThan(0)
  for (const route of pending.splice(0)) await fulfill(route, 200, { ...snapshot, title: 'Retry result' })
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Retry result')
  for (const route of old) await fulfill(route, 200, { ...snapshot, title: 'Stale result' })
  await page.clock.runFor(50)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Retry result')
})

test('changing share ID drops old content and ignores an out-of-order response', async ({ page }) => {
  const pending = []
  await page.route(apiPattern, route => { pending.push(route) })
  await page.goto('/share/first')
  await expect.poll(() => pending.length).toBeGreaterThan(0)
  const old = pending.splice(0)
  await page.evaluate(() => { history.pushState({}, '', '/share/second'); dispatchEvent(new PopStateEvent('popstate')) })
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('SQL ที่แชร์')
  await expect.poll(() => pending.some(route => new URL(route.request().url()).searchParams.get('id') === 'second')).toBe(true)
  for (const route of pending.splice(0)) await fulfill(route, 200, { ...snapshot, title: 'Second share' })
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Second share')
  for (const route of old) await fulfill(route, 500, { error: 'Old failure' })
  await page.waitForTimeout(100)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Second share')
  await expect(page.getByRole('alert')).toHaveCount(0)
})
