import { test, expect } from '@playwright/test'
import { writeFileSync } from 'node:fs'

for (const input of ['mouse', 'keyboard']) {
test(`pressed buttons retain readable text across action variants: ${input}`, async ({ page, context }) => {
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
  const controls = [
    page.getByRole('button', { name: 'รัน SQL', exact: true }),
    page.getByRole('button', { name: 'แชร์ SQL สาธารณะ', exact: true }),
    page.getByRole('button', { name: 'รีเซ็ต', exact: true }),
    page.locator('.sidebar button.link').first(),
    page.getByRole('tab', { name: /ผลลัพธ์/ }),
  ]
  const observations = []
  for (const control of controls) {
    if (input === 'mouse') {
      await control.hover()
      await page.mouse.down()
    } else {
      await page.mouse.move(0, 0)
      await control.focus()
      await page.keyboard.down('Space')
    }
    try {
      await control.evaluate(async e => { await Promise.all(e.getAnimations().map(a => a.finished.catch(() => {}))) })
      const colors = await control.evaluate(e => {
        let parent = e
        while (parent && getComputedStyle(parent).backgroundColor === 'rgba(0, 0, 0, 0)') parent = parent.parentElement
        return { name: e.textContent, active: e.matches(':active'), foreground: getComputedStyle(e).color,
          background: parent ? getComputedStyle(parent).backgroundColor : 'rgb(255, 255, 255)' }
      })
      const luminance = rgb => {
        const c = rgb.match(/\d+/g).slice(0, 3).map(Number).map(v => {
          const s = v / 255
          return s <= .04045 ? s / 12.92 : ((s + .055) / 1.055) ** 2.4
        })
        return c[0] * .2126 + c[1] * .7152 + c[2] * .0722
      }
      const values = [luminance(colors.foreground), luminance(colors.background)].sort((a, b) => b - a)
      colors.ratio = (values[0] + .05) / (values[1] + .05)
      observations.push(colors)
      expect(colors.active, colors.name).toBe(true)
      expect.soft(colors.ratio, colors.name).toBeGreaterThanOrEqual(4.5)
    } finally {
      // Releasing away from the button cancels the click; do not reset/share/run.
      if (input === 'mouse') {
        await page.mouse.move(0, 0)
        await page.mouse.up()
      } else {
        await page.getByRole('main').focus()
        await page.keyboard.up('Space')
      }
    }
  }
  const proof = test.info().outputPath(`pressed-${input}.json`)
  writeFileSync(proof, JSON.stringify(observations, null, 2))
  await test.info().attach('pressed-colors', { path: proof, contentType: 'application/json' })
})
}
