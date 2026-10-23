import { test, expect } from '@playwright/test'

test.beforeEach(async ({ context }) => {
  // Abort any remote request, including the real API and a Monaco CDN.
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    const localBlob = url.protocol === 'blob:' && url.pathname.startsWith('http://127.0.0.1:4173/')
    return url.hostname === '127.0.0.1' || localBlob ? route.continue() : route.abort()
  })
})

async function login(page, email = 'student1@test.com') {
  await page.goto('/login')
  await page.getByLabel('อีเมล', { exact: true }).fill(email)
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('Demo#2026')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'สร้าง Playground', exact: true })).toBeEnabled()
}

async function provision(page) {
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.getByRole('img', { name: /ER diagram/ })).toBeVisible()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
}

test('draft storage errors keep the editor usable and explain that SQL is not saved', async ({ page }) => {
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.addInitScript(() => {
    const get = Storage.prototype.getItem
    const set = Storage.prototype.setItem
    Storage.prototype.getItem = function (key) {
      if (key.startsWith('sqlpg_draft_')) throw new DOMException('Draft read blocked', 'SecurityError')
      return get.call(this, key)
    }
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith('sqlpg_draft_')) throw new DOMException('Draft quota full', 'QuotaExceededError')
      return set.call(this, key, value)
    }
  })
  await login(page)
  await provision(page)
  await typeSql(page, 'SELECT * FROM students LIMIT 2;')
  await page.keyboard.press('ControlOrMeta+Enter')
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(2)
  await expect(page.getByText('บันทึก SQL ไว้ในแท็บไม่ได้ SQL ยังอยู่ใน editor แต่จะหายเมื่อโหลดหน้าใหม่')).toBeVisible()
  expect(errors).toEqual([])
})

test('sample SQL with quoted fixture names still runs in mock mode', async ({ page }) => {
  await login(page)
  await provision(page)
  await page.locator('.table-explorer details').filter({ hasText: 'students' })
    .getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).click()
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(3)
})

async function typeSql(page, sql) {
  const editor = page.locator('.monaco-editor textarea.inputarea')
  await editor.waitFor({ state: 'visible' })
  await editor.focus()
  await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.insertText(sql)
  // Wait for Monaco input to reach controlled state before the next action.
  await expect.poll(() => page.evaluate(expected => {
    try {
      return sessionStorage.getItem('sqlpg_draft_' + sessionStorage.getItem('sqlpg_user_id')) === expected
    } catch (error) {
      // The storage-denial case verifies the actual query result instead.
      if (error.name === 'SecurityError') return true
      throw error
    }
  }, sql)).toBe(true)
}

test('wrong password stays on Login; successful login does not auto-create a playground', async ({ page }) => {
  await page.goto('/login')
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: test.info().outputPath('login-desktop.png'), fullPage: true })
  await page.getByLabel('อีเมล', { exact: true }).fill('student1@test.com')
  await page.getByLabel('รหัสผ่าน', { exact: true }).fill('wrong-password')
  await page.getByRole('button', { name: 'เข้าสู่ระบบ', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('อีเมลหรือรหัสผ่านไม่ถูกต้อง ตรวจสอบแล้วลองใหม่')
  await expect(page.getByLabel('อีเมล', { exact: true })).toHaveValue('student1@test.com')
  await expect(page.getByLabel('รหัสผ่าน', { exact: true })).toHaveValue('wrong-password')
  await login(page)
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeDisabled()
  await expect(page.getByText('โหมดฝึกด้วยข้อมูลจำลอง', { exact: false })).toBeVisible()
  await expect(page.getByRole('button', { name: /สมัครสมาชิก/ })).toHaveCount(0)
})

test('create/import/ER/query shortcut/CSV/history reuse work without remote resources', async ({ page }) => {
  await login(page)
  await provision(page)
  await expect(page.locator('.relationship-list')).toContainText('enrollments.student_id → students.id')
  await page.screenshot({ path: test.info().outputPath('schema-desktop.png'), fullPage: true })
  await typeSql(page, 'SELECT * FROM students LIMIT 2;')
  await page.keyboard.press('ControlOrMeta+Enter')
  const results = page.getByRole('region', { name: 'ผลลัพธ์ query' })
  await expect(results.locator('tbody tr')).toHaveCount(2)
  await page.getByRole('tab', { name: 'ER diagram', exact: true }).focus()
  await page.keyboard.press('ArrowLeft')
  await expect(page.getByRole('tab', { name: /ผลลัพธ์/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await page.getByRole('heading', { name: 'SQL Editor', exact: true }).click()
  await page.screenshot({ path: test.info().outputPath('editor-desktop.png'), fullPage: true })
  // Check the actual Blob generated by the UI. Saving to disk is a separate
  // manual check: this Windows headless environment leaves downloads pending.
  await page.evaluate(() => {
    const create = URL.createObjectURL.bind(URL)
    URL.createObjectURL = (blob) => {
      if (blob.type.startsWith('text/csv')) {
        window.exportedCsv = blob.text()
        window.exportedCsvBytes = blob.arrayBuffer().then((buffer) => [...new Uint8Array(buffer)])
      }
      return create(blob)
    }
  })
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export CSV' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe('result.csv')
  const csv = await page.evaluate(() => window.exportedCsv)
  expect(csv).toBe('id,name\r\n1,Anan\r\n2,Benja')
  expect((await page.evaluate(() => window.exportedCsvBytes)).slice(0, 3)).toEqual([239, 187, 191])
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByRole('cell', { name: 'SELECT * FROM students LIMIT 2;', exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'ใช้ SQL นี้', exact: true }).click()
  await expect(page.getByText('นำ SQL จากประวัติมาแล้ว', { exact: false })).toBeVisible()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toHaveCount(0)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(2)
})

test('SQL sandbox 403 preserves login and appears as BLOCKED in History', async ({ page }) => {
  await login(page)
  await provision(page)
  await typeSql(page, 'DROP DATABASE demo;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.locator('.message[role="alert"]')).toContainText('Security check failed')
  await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
  await typeSql(page, 'ALTER USER r_0123456789ab SET statement_timeout = 0;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.locator('.message[role="alert"]')).toContainText('Security check failed')
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByRole('cell', { name: 'BLOCKED', exact: true })).toHaveCount(2)
})

test('expired auth redirects on any protected page including History', async ({ page }) => {
  await login(page)
  // Seed an expired mock token to test the rendered redirect; never call AWS.
  await page.evaluate(() => sessionStorage.setItem('sqlpg_token', 'mock.0123456789ab.1'))
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByText('การเข้าสู่ระบบหมดอายุหรือยืนยันตัวตนไม่ได้', { exact: false })).toBeVisible()
})

test('mock expiry clears stale results, allows recreation, and retains SQL draft', async ({ page }) => {
  await login(page)
  await provision(page)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toBeVisible()
  await page.getByText('ซ้อมกรณีหมดอายุด้วย mock', { exact: true }).click()
  await page.getByRole('button', { name: 'จำลอง Playground หมดอายุ', exact: true }).click()
  await expect(page.getByText('Playground หมดอายุหรือถูกลบแล้ว', { exact: false })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Export CSV' })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeDisabled()
  await provision(page)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(3)
})

test('reset/delete require confirmation; a cancelled delete retains the playground', async ({ page }) => {
  await login(page)
  await provision(page)
  const modal = page.locator('.modal-card[role="dialog"]')
  await page.getByRole('button', { name: 'ลบ Playground', exact: true }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()
  await expect(modal).toBeHidden()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'รีเซ็ต', exact: true }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'รีเซ็ตและนำเข้า' }).click()
  await expect(modal).toBeHidden()
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: 'ลบ Playground', exact: true }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ลบ Playground' }).click()
  await expect(modal).toBeHidden()
  await expect(page.getByRole('button', { name: 'สร้าง Playground', exact: true })).toBeEnabled()
})

test('shared mock snapshot survives a reload and is readable after logout', async ({ page }) => {
  await login(page)
  await provision(page)
  const share = page.getByRole('button', { name: 'แชร์ SQL สาธารณะ', exact: true })
  await expect(share).toHaveAccessibleDescription(/ใครมีลิงก์อ่านได้โดยไม่ต้องเข้าสู่ระบบ.*ไม่รวมแถวผลลัพธ์/)
  await expect(page.locator('#share-scope')).toBeVisible()
  await share.click()
  const link = page.locator('.share-link a')
  await expect(link).toBeVisible()
  const href = await link.getAttribute('href')
  await page.getByRole('button', { name: 'ออกจากระบบ', exact: true }).click()
  await page.goto(href)
  await expect(page.getByRole('heading', { name: 'My query', exact: true })).toBeVisible()
  await expect(page.getByText('ชุดข้อมูลที่ผู้แชร์เลือก: school', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.locator('pre')).toContainText('SELECT * FROM students LIMIT 5;')
})

test('mobile layout and two mock accounts keep drafts/history apart', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await login(page)
  await provision(page)
  await typeSql(page, 'SELECT 1;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(1)
  await expect(page.getByRole('button', { name: 'รัน SQL', exact: true })).toBeEnabled()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: test.info().outputPath('editor-mobile.png'), fullPage: true })
  await page.getByRole('button', { name: 'ออกจากระบบ', exact: true }).click()
  await login(page, 'student2@test.com')
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByRole('table', { name: 'ประวัติ Query', exact: true })).toHaveCount(0)
  await expect(page.getByText(/^ยังไม่มีประวัติ/)).toBeVisible()
  await expect(page.getByRole('link', { name: 'ไป Editor เพื่อเริ่มรัน SQL', exact: true })).toBeVisible()
})

test('Thai CSV bytes from the Export button retain the UTF-8 BOM and Thai rows', async ({ page }) => {
  await login(page)
  await provision(page)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('cell', { name: 'ชัย นักเรียน', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Export CSV' })).toBeEnabled()
  await page.evaluate(() => {
    const create = URL.createObjectURL.bind(URL)
    URL.createObjectURL = (blob) => {
      if (blob.type.startsWith('text/csv')) {
        window.thaiCsv = blob.text()
        window.thaiCsvBytes = blob.arrayBuffer().then((buffer) => [...new Uint8Array(buffer)])
      }
      return create(blob)
    }
  })
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export CSV' }).click()
  expect((await downloadPromise).suggestedFilename()).toBe('result.csv')
  expect(await page.evaluate(() => window.thaiCsv)).toContain('3,ชัย นักเรียน')
  expect((await page.evaluate(() => window.thaiCsvBytes)).slice(0, 3)).toEqual([239, 187, 191])
})

test('exercise tab: hint, solution, insert into the editor with a confirmation, done mark', async ({ page }) => {
  const draft = () => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))

  await login(page)
  await provision(page)
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const panel = page.locator('#exercises-panel')
  await expect(panel.getByText('โหมด mock', { exact: false })).toBeVisible()
  await expect(panel.getByRole('heading', { name: /ระดับ 1/ })).toBeVisible()
  await expect(panel.getByText('ยังไม่ได้นำเข้าชุด', { exact: false })).toHaveCount(0)

  const first = panel.locator('li.exercise').first()
  await expect(first.locator('pre.solution')).toBeHidden()
  await first.getByText('ดูคำใบ้', { exact: true }).click()
  await expect(first.getByText('LIMIT ตัดจำนวนแถว', { exact: false })).toBeVisible()
  await first.getByText('ดูเฉลย', { exact: true }).click()
  await expect(first.locator('pre.solution')).toBeVisible()
  await expect(first.locator('pre.solution')).toHaveText('SELECT * FROM students LIMIT 2;')

  // The editor still holds the untouched starting SQL: nothing to lose, so no question is asked.
  await first.getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
  await expect.poll(draft).toBe('SELECT * FROM students LIMIT 2;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(2)

  // SQL typed by hand and then run is nothing to lose either.
  await typeSql(page, 'SELECT 1;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(1)
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const second = panel.locator('li.exercise').nth(1).getByRole('button', { name: /^ใส่เฉลยลง editor/ })
  await second.click()
  await expect.poll(draft).toBe('SELECT * FROM enrollments LIMIT 5;')

  // SQL that was typed and not run is kept unless the user agrees to replace it.
  await typeSql(page, 'SELECT 3;')
  await expect.poll(draft).toBe('SELECT 3;')
  const modal = page.locator('.modal-card[role="dialog"]')
  await first.getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()
  await expect(modal).toBeHidden()
  expect(await draft()).toBe('SELECT 3;')
  await first.getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ใส่เฉลย' }).click()
  await expect(modal).toBeHidden()
  await expect.poll(draft).toBe('SELECT * FROM students LIMIT 2;')

  const firstDone = first.getByRole('checkbox', { name: /^ทำแล้ว/ })
  await expect(firstDone).toHaveAccessibleName(/นักศึกษา 2 คนแรก/)
  await firstDone.check()
  await expect(panel.locator('li.exercise.done')).toHaveCount(1)
  await page.reload()
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(page.locator('#exercises-panel li.exercise').first().getByRole('checkbox', { name: /^ทำแล้ว/ })).toBeChecked()
})

test('company dataset: import warning, then the self reference of employees is drawn as a loop', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
  await page.getByLabel('เลือกชุดข้อมูล').selectOption('company')
  await expect(page.getByText('ยาก · 2 ตาราง · 2 โจทย์', { exact: true })).toBeVisible()
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(page.locator('#exercises-panel').getByText('ยังไม่ได้นำเข้าชุด', { exact: false })).toBeVisible()

  await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
  await expect(page.locator('.relationship-list')).toContainText('employees.manager_id → employees.id')
  // Shared sample schemas also have an employees self reference; keep the diagram on the private tables.
  await page.getByRole('tab', { name: /^ตารางส่วนตัว/ }).click()
  const loop = page.locator('path.fk-self')
  await expect(loop).toHaveCount(1)
  const box = await loop.boundingBox()
  expect(box.width).toBeGreaterThanOrEqual(20)
  expect(box.height).toBeGreaterThanOrEqual(20)
  // The diagram is not shrunk to a clamp: column text stays readable and the loop sits right of its table.
  const text = await page.locator('.er-table text').nth(1).boundingBox()
  expect(text.height).toBeGreaterThanOrEqual(11)
  await expect(page.locator('.schema-graph svg')).toHaveCSS('max-height', 'none')
  // Compare in the SVG's own units: the rendered box of the path also holds the arrow head, which pokes into the table border.
  const geometry = await page.evaluate(() => ({
    loop: document.querySelector('path.fk-self').getBBox().x,
    table: [...document.querySelectorAll('.er-table')].find((g) => g.textContent.includes('employees')).querySelector('rect').getBBox().width
      + new DOMMatrix(getComputedStyle([...document.querySelectorAll('.er-table')].find((g) => g.textContent.includes('employees'))).transform).e,
  }))
  expect(geometry.loop).toBeGreaterThanOrEqual(geometry.table - 1)

  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(page.locator('#exercises-panel li.exercise')).toHaveCount(2)
  await expect(page.locator('#exercises-panel').getByText('ยังไม่ได้นำเข้าชุด', { exact: false })).toHaveCount(0)
})

test('after inserting a solution from the last card the editor is on screen and has the keyboard focus', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 520 })
  let dialogs = 0
  page.on('dialog', (dialog) => { dialogs += 1; return dialog.dismiss() })
  await login(page)
  await provision(page)
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const cards = page.locator('#exercises-panel li.exercise')
  await cards.last().getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
  await expect(page.locator('.query-panel')).toBeInViewport({ ratio: 0.99 })
  await expect(page.locator('.monaco-editor textarea.inputarea')).toBeFocused()
  // The editor holds an inserted solution nobody edited: replacing it asks nothing.
  await cards.first().getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
})

test('the three tabs and both count badges remain single-line on a 320 px phone', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 })
  await login(page)
  await provision(page)
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' })).toBeVisible()
  await expect(page.locator('#results-tab .tab-count')).toBeVisible()
  await expect(page.locator('#exercises-tab .tab-count')).toBeVisible()
  const panel = await page.locator('.data-panel').boundingBox()
  const tab = await page.locator('#exercises-tab').boundingBox()
  expect(tab.x + tab.width).toBeLessThanOrEqual(panel.x + panel.width)
  expect(tab.height).toBeLessThan(60)
  expect(await page.locator('.data-tabs').evaluate(e => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight)).toBe(true)
  await page.getByRole('tab', { name: /ผลลัพธ์/ }).press('ArrowRight')
  await expect(page.getByRole('tab', { name: 'ER diagram', exact: true })).toBeFocused()
  await expect(page.getByRole('tab', { name: 'ER diagram', exact: true })).toHaveAttribute('aria-selected', 'true')
  await page.screenshot({ path: test.info().outputPath('polished-tabs-320-focus.png') })
})
test('an exercise that was started stays above the editor while the result is shown', async ({ page }) => {
  const draft = () => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
  await login(page)
  await provision(page)
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const panel = page.locator('#exercises-panel')
  const active = page.getByRole('region', { name: 'โจทย์ที่กำลังทำ' })
  await expect(active).toHaveCount(0)

  await panel.locator('li.exercise').first().getByRole('button', { name: /^เริ่มทำข้อนี้/ }).click()
  await expect(active.getByRole('heading', { name: 'นักศึกษา 2 คนแรก' })).toBeVisible()
  await expect(active).toContainText('แสดงนักศึกษา 2 แถวแรก')
  await expect(active).toBeInViewport()
  await expect(page.locator('.monaco-editor textarea.inputarea')).toBeFocused()
  await expect(panel.locator('li.exercise.active')).toHaveCount(1)
  // Starting an exercise does not touch the SQL in the editor.
  expect(await draft()).toBe('SELECT * FROM students LIMIT 5;')

  // Running switches the lower panel to the result; the exercise is still on screen.
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(3)
  await expect(active.getByRole('heading', { name: 'นักศึกษา 2 คนแรก' })).toBeVisible()
  await active.getByText('ดูคำใบ้', { exact: true }).click()
  await expect(active.getByText('LIMIT ตัดจำนวนแถว', { exact: false })).toBeVisible()

  // The done mark above the editor and the one in the list are the same mark.
  await active.getByRole('checkbox', { name: /^ทำแล้ว/ }).check()
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(panel.locator('li.exercise.done')).toHaveCount(1)
  await expect(panel.locator('li.exercise').first().getByRole('checkbox', { name: /^ทำแล้ว/ })).toBeChecked()

  // Inserting the solution of another exercise makes that one the current exercise.
  await panel.locator('li.exercise').nth(1).getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
  await expect(active.getByRole('heading', { name: 'การลงทะเบียนทั้งหมด' })).toBeVisible()

  // The exercise belongs to its dataset: it is hidden for another dataset and can be closed.
  await page.getByLabel('เลือกชุดข้อมูล').selectOption('shop')
  await expect(active).toHaveCount(0)
  await page.getByLabel('เลือกชุดข้อมูล').selectOption('school')
  await expect(active).toBeVisible()
  await active.getByRole('button', { name: 'ปิดโจทย์', exact: true }).click()
  await expect(active).toHaveCount(0)
  await expect(page.locator('.monaco-editor textarea.inputarea')).toBeFocused()
})

test('done marks are still there in a new tab of the same browser', async ({ page, context }) => {
  await login(page)
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await page.locator('#exercises-panel li.exercise').first().getByRole('checkbox', { name: /^ทำแล้ว/ }).check()
  await expect(page.locator('#exercises-panel li.exercise.done')).toHaveCount(1)

  const second = await context.newPage()
  await login(second)
  await second.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const mark = second.locator('#exercises-panel li.exercise').first().getByRole('checkbox', { name: /^ทำแล้ว/ })
  await expect(mark).toBeChecked()
  // A change in one tab shows up in the other tab of the same account.
  await mark.uncheck()
  await expect(page.locator('#exercises-panel li.exercise.done')).toHaveCount(0)
  await mark.check()
  await expect(page.locator('#exercises-panel li.exercise.done')).toHaveCount(1)
  // Another account on the same browser has its own marks.
  await second.evaluate(() => sessionStorage.clear())
  await login(second, 'student2@test.com')
  await second.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  await expect(second.locator('#exercises-panel li.exercise.done')).toHaveCount(0)
})

test('a failed attempt is kept unless the user agrees, and Ctrl+Z brings back the replaced SQL', async ({ page }) => {
  const draft = () => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
  await login(page)
  await provision(page)

  await typeSql(page, 'SELECT name FROM students WHERE id = 1;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.locator('.message.error')).toContainText('Mock รองรับ')
  await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
  const insert = page.locator('#exercises-panel li.exercise').first().getByRole('button', { name: /^ใส่เฉลยลง editor/ })
  const modal = page.locator('.modal-card[role="dialog"]')
  await insert.click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()
  await expect(modal).toBeHidden()
  expect(await draft()).toBe('SELECT name FROM students WHERE id = 1;')

  await insert.click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ใส่เฉลย' }).click()
  await expect(modal).toBeHidden()
  await expect.poll(draft).toBe('SELECT * FROM students LIMIT 2;')
  await expect(page.getByRole('status').filter({ hasText: 'ใส่เฉลยลง editor แล้ว' })).toContainText('Z')
  await expect(page.locator('.monaco-editor textarea.inputarea')).toBeFocused()
  await page.keyboard.press('ControlOrMeta+Z')
  await expect.poll(draft).toBe('SELECT name FROM students WHERE id = 1;')
})
test('SQL brought from History counts as run only when it ran with success', async ({ page }) => {
  const draft = () => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
  const modal = page.locator('.modal-card[role="dialog"]')
  const reuse = async (text) => {
    await page.getByRole('link', { name: 'History', exact: true }).click()
    await page.getByRole('row').filter({ hasText: text }).first().getByRole('link', { name: 'ใช้ SQL นี้' }).click()
    await expect(page.getByRole('heading', { name: 'SQL Editor' })).toBeVisible()
    await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
    await page.locator('#exercises-panel li.exercise').first().getByRole('button', { name: /^ใส่เฉลยลง editor/ }).click()
  }
  await login(page)
  await provision(page)
  await typeSql(page, 'SELECT 1;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.getByRole('region', { name: 'ผลลัพธ์ query' }).locator('tbody tr')).toHaveCount(1)
  await typeSql(page, 'SELECT name FROM students WHERE id = 1;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.locator('.message.error')).toContainText('Mock รองรับ')

  // The failed statement comes back from History: it is still an attempt, so the question is asked.
  await reuse('WHERE id = 1')
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()
  await expect(modal).toBeHidden()
  expect(await draft()).toBe('SELECT name FROM students WHERE id = 1;')
  // The statement that ran with success is nothing to lose.
  await reuse('SELECT 1;')
  await expect.poll(draft).toBe('SELECT * FROM students LIMIT 2;')
})

for (const width of [1280, 640, 390, 320]) {
  test(`selected dataset and existing tables stay distinct at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    await login(page)
    await provision(page)
    const selection = page.getByLabel('เลือกชุดข้อมูล', { exact: true })
    await expect(page.locator('#dataset-current')).toHaveText('ตารางส่วนตัวครบชุด: School')
    await selection.selectOption('shop')
    await expect(selection).toHaveValue('shop')
    await expect(page.locator('#dataset-current')).toHaveText('ตารางส่วนตัวครบชุด: School')
    await expect(selection).toHaveAccessibleDescription(/ตารางที่มีอยู่ยังไม่เปลี่ยน.*School/)
    await expect(page.locator('.table-explorer details').filter({ hasText: 'students' })).toHaveCount(1)
    await expect(page.locator('#share-scope')).toContainText('(Shop)')
    await expect(page.getByRole('checkbox', { name: 'Explain', exact: true })).toHaveAccessibleDescription(/แผนการประมวลผล/)
    await page.getByRole('tab', { name: /โจทย์ฝึก/ }).click()
    await expect(page.locator('#dataset-current')).toBeVisible()
    await expect(page.locator('#exercises-panel')).toContainText('ระบบไม่ได้ตรวจหรือให้คะแนน SQL')
    await page.getByText('ผลของนำเข้าและรีเซ็ต', { exact: true }).click()
    await expect(page.locator('.sidebar')).toContainText('ลบตารางส่วนตัวทั้งหมด')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: test.info().outputPath(`clarified-${width}.png`), fullPage: true })
    await page.getByRole('button', { name: 'นำเข้า', exact: true }).click()
    await expect(page.locator('#dataset-current')).toHaveText('ตารางส่วนตัวครบชุด: Shop')
  })
}

for (const width of [1280, 390]) {
  test(`sample insertion protects a fresh draft and one undo restores every character at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await login(page)
    await provision(page)
    const editor = page.locator('.monaco-editor textarea.inputarea')
    const draft = () => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
    await typeSql(page, 'SELECT 1; -- ร่าง🙂 ')
    await page.keyboard.insertText('latest_word')
    const original = 'SELECT 1; -- ร่าง🙂 latest_word'
    await expect.poll(draft).toBe(original)
    const explorer = page.locator('.table-explorer')
    if (!await explorer.getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true }).first().isVisible()) {
      await explorer.locator(':scope > summary').click()
    }
    const insert = explorer.locator('details').filter({ hasText: 'students' })
      .getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true })
    const modal = page.locator('.modal-card[role="dialog"]')
    await insert.click()
    await expect(modal).toBeVisible()
    await modal.getByRole('button', { name: 'ยกเลิก' }).click()
    await expect(modal).toBeHidden()
    expect(await draft()).toBe(original)
    await insert.click()
    await expect(modal).toBeVisible()
    await modal.getByRole('button', { name: 'แทนที่คำสั่ง' }).click()
    await expect(modal).toBeHidden()
    await expect.poll(draft).toBe('SELECT * FROM "students" LIMIT 5;')
    await expect(editor).toBeFocused()
    await expect(page.getByRole('status').filter({ hasText: 'ใส่ตัวอย่างลง editor แล้ว' })).toContainText('Z')
    await page.keyboard.press('ControlOrMeta+Z')
    await expect.poll(draft).toBe(original)
    await page.keyboard.press('ControlOrMeta+Shift+Z')
    await expect.poll(draft).toBe('SELECT * FROM "students" LIMIT 5;')
    await insert.click()
    await expect(page.getByRole('status').filter({ hasText: 'เลือกตัวอย่างเดิม จึงไม่ได้แทน SQL ซ้ำ' })).toBeVisible()
    await expect(editor).toBeFocused()
    await page.keyboard.press('ControlOrMeta+Z')
    await expect.poll(draft).toBe(original)
    await page.screenshot({ path: test.info().outputPath(`sample-draft-restored-${width}.png`), fullPage: true })
  })
}

test('samples keep failed SQL until consent but untouched inserted samples need no repeated question', async ({ page }) => {
  await login(page)
  await provision(page)
  const draft = () => page.evaluate(() => sessionStorage.getItem('sqlpg_draft_0123456789ab'))
  await typeSql(page, 'SELECT name FROM students;')
  await page.getByRole('button', { name: 'รัน SQL', exact: true }).click()
  await expect(page.locator('.message.error')).toContainText('Mock รองรับ')
  const sample = table => page.locator('.table-explorer details').filter({ hasText: table })
    .getByRole('button', { name: 'ใส่ตัวอย่าง SQL', exact: true })
  const modal = page.locator('.modal-card[role="dialog"]')
  await sample('students').click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'ยกเลิก' }).click()
  await expect(modal).toBeHidden()
  expect(await draft()).toBe('SELECT name FROM students;')
  await sample('students').click()
  await expect(modal).toBeVisible()
  await modal.getByRole('button', { name: 'แทนที่คำสั่ง' }).click()
  await expect(modal).toBeHidden()
  await expect.poll(draft).toBe('SELECT * FROM "students" LIMIT 5;')
  await sample('enrollments').click()
  await expect.poll(draft).toBe('SELECT * FROM "enrollments" LIMIT 5;')
  await page.keyboard.press('ControlOrMeta+Z')
  await expect.poll(draft).toBe('SELECT * FROM "students" LIMIT 5;')
  await page.keyboard.press('ControlOrMeta+Z')
  await expect.poll(draft).toBe('SELECT name FROM students;')
})

for (const width of [1280, 320]) {
  test(`import and reset explain their scope before action and cancelled reset keeps School at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await login(page)
    await provision(page)
    await page.getByLabel('เลือกชุดข้อมูล', { exact: true }).selectOption('shop')
    const importButton = page.getByRole('button', { name: 'นำเข้า', exact: true })
    const resetButton = page.getByRole('button', { name: 'รีเซ็ต', exact: true })
    await expect(page.locator('#import-impact')).toBeVisible()
    await expect(page.locator('#reset-impact')).toBeVisible()
    await expect(importButton).toHaveAccessibleDescription('นำเข้า: แทนตารางและข้อมูลของชุดที่เลือก')
    await expect(resetButton).toHaveAccessibleDescription('รีเซ็ต: ลบตารางส่วนตัวทั้งหมด แล้วนำเข้าชุดที่เลือก')
    await resetButton.click()
    const modal = page.locator('.modal-card[role="dialog"]')
    await expect(modal).toBeVisible()
    const resetMessage = await modal.locator('#modal-desc').textContent()
    expect(resetMessage).toContain('ตารางส่วนตัวทั้งหมด')
    expect(resetMessage).toContain('Shop')
    await modal.getByRole('button', { name: 'ยกเลิก' }).click()
    await expect(modal).toBeHidden()
    await expect(page.locator('#dataset-current')).toHaveText('ตารางส่วนตัวครบชุด: School')
    await expect(page.locator('.table-explorer details').filter({ hasText: 'students' })).toHaveCount(1)
    await expect(page.getByLabel('เลือกชุดข้อมูล', { exact: true })).toHaveValue('shop')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: test.info().outputPath(`action-scope-${width}.png`), fullPage: true })
  })
}

test('a failed datasets request keeps the session, shows a Thai retry and disables import until loaded', async ({ page }) => {
  await login(page)
  await page.getByRole('button', { name: 'สร้าง Playground', exact: true }).click()
  await expect(page.getByRole('button', { name: 'ลบ Playground' })).toBeVisible()
  await page.evaluate(() => sessionStorage.setItem('sqlpg_mock_datasets_fail', '1'))
  await page.reload()
  await expect(page.getByText('โหลดรายการชุดข้อมูลไม่ได้')).toBeVisible()
  await expect(page.getByRole('button', { name: 'ลบ Playground' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'รีเซ็ต', exact: true })).toBeDisabled()
  await expect(page.locator('#dataset option')).toHaveCount(0)
  await page.evaluate(() => sessionStorage.removeItem('sqlpg_mock_datasets_fail'))
  await page.getByRole('button', { name: 'ลองอีกครั้ง', exact: true }).click()
  await expect(page.getByText('โหลดรายการชุดข้อมูลไม่ได้')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'นำเข้า', exact: true })).toBeEnabled()
})
