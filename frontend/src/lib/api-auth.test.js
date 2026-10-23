import { afterEach, beforeEach, expect, test, vi } from 'vitest'

let values
let api, auth, displayError
beforeEach(async () => {
  vi.resetModules()
  vi.stubEnv('VITE_USE_MOCK', 'false')
  vi.stubEnv('VITE_API_BASE', 'https://api.example.invalid')
  values = new Map()
  vi.stubGlobal('sessionStorage', {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
  })
  ;({ api, auth, displayError } = await import('./api.js'))
  auth.set('fixture-token', '0123456789ab')
})
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.useRealTimers() })
function respond(status, body) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ status, json: async () => body }))
}

test('a 401 on query History notifies the auth boundary and clears only auth data', async () => {
  values.set('sqlpg_draft_0123456789ab', 'SELECT 1;')
  const changed = vi.fn()
  auth.subscribe(changed)
  respond(401, { message: 'Unauthorized' })
  await expect(api.history()).rejects.toMatchObject({ status: 401 })
  expect(auth.token).toBe(null)
  expect(values.get('sqlpg_auth_notice')).toBe('expired')
  expect(values.get('sqlpg_draft_0123456789ab')).toBe('SELECT 1;')
  expect(changed).toHaveBeenCalledOnce()
})

test('a Gateway Forbidden clears rejected auth', async () => {
  respond(403, { message: 'Forbidden' })
  await expect(api.getSession()).rejects.toMatchObject({ status: 403 })
  expect(auth.token).toBe(null)
})

test('a sandbox SQL 403 keeps the login and exposes the error', async () => {
  respond(403, { status: 'error', error: 'Security check failed' })
  await expect(api.execute('DROP DATABASE demo')).rejects.toMatchObject({ status: 403, message: 'Security check failed' })
  expect(auth.token).toBe('fixture-token')
})

test('wrong credentials on the public login route do not label an existing token expired', async () => {
  respond(401, { error: { code: 'UNAUTHORIZED', message: 'Incorrect email or password' } })
  await expect(api.login('student1@test.com', 'wrong')).rejects.toMatchObject({ message: 'Incorrect email or password' })
  expect(values.has('sqlpg_auth_notice')).toBe(false)
})

test('a lease rejection retries once; other 409 responses do not repeat a mutation', async () => {
  vi.useFakeTimers()
  const fetch = vi.fn()
    .mockResolvedValueOnce({ status: 409, json: async () => ({ error: { code: 'SESSION_UNAVAILABLE', message: 'busy' } }) })
    .mockResolvedValueOnce({ status: 200, json: async () => ({ rows: [[1]] }) })
  vi.stubGlobal('fetch', fetch)
  const result = api.execute('SELECT 1')
  await vi.runAllTimersAsync()
  expect(await result).toEqual({ rows: [[1]] })
  expect(fetch).toHaveBeenCalledTimes(2)
  respond(409, { error: { code: 'CONFLICT', message: 'conflict' } })
  await expect(api.createSession()).rejects.toMatchObject({ status: 409 })
  expect(globalThis.fetch).toHaveBeenCalledOnce()
})

test('a playground that stays unavailable after the retry is explained in Thai', async () => {
  vi.useFakeTimers()
  respond(409, { error: { code: 'SESSION_UNAVAILABLE', message: 'Playground unavailable or busy; retry shortly' } })
  const failure = expect(api.execute('SELECT 1')).rejects.toMatchObject({
    status: 409, message: 'Playground ยังไม่พร้อมใช้งานตอนนี้ รอสักครู่แล้วลองอีกครั้ง',
  })
  await vi.runAllTimersAsync()
  await failure
  expect(globalThis.fetch).toHaveBeenCalledTimes(2)
})

test('a missing playground keeps the 404 body the editor checks for', async () => {
  respond(404, { error: 'No active playground found' })
  await expect(api.execute('SELECT 1')).rejects.toMatchObject({ status: 404, body: { error: 'No active playground found' } })
})

test('explicit renewal sends only the current Bearer token and no identity/body', async () => {
  respond(200, { token: 'next', user_id: '0123456789ab', expires_at: 9000 })
  await api.renewAuth()
  expect(fetch).toHaveBeenCalledWith('https://api.example.invalid/auth/renew', {
    method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer fixture-token' }, body: undefined,
    signal: expect.any(AbortSignal),
  })
})

test('auth timing accounts for server clock offset and clearing never removes SQL', () => {
  vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
  auth.set('opaque', '0123456789ab', { expires_at: 9000, server_time: 1800 })
  expect(auth.now).toBe(1800)
  expect(auth.expiresAt).toBe(9000)
  values.set('sqlpg_draft_0123456789ab', 'SELECT 1;')
  auth.clear()
  expect(auth.expiresAt).toBe(null)
  expect(values.get('sqlpg_draft_0123456789ab')).toBe('SELECT 1;')
})

test('a late 401 for an old token does not discard a renewed token', async () => {
  let release
  vi.stubGlobal('fetch', vi.fn().mockReturnValue(new Promise((resolve) => { release = () => resolve({ status: 401, json: async () => ({ message: 'Unauthorized' }) }) })))
  const pending = api.history()
  auth.set('renewed-token', '0123456789ab')
  release()
  await expect(pending).rejects.toMatchObject({ status: 401 })
  expect(auth.token).toBe('renewed-token')
  expect(values.has('sqlpg_auth_notice')).toBe(false)
})

test('a statement timeout is explained in Thai and keeps the database message', async () => {
  respond(408, { status: 'error', error: 'Query execution cancelled: 10s statement timeout exceeded' })
  const e = await api.execute('SELECT pg_sleep(20)').catch((err) => err)
  expect(e.status).toBe(408)
  expect(e.message).toBe('Query execution cancelled: 10s statement timeout exceeded')
  expect(displayError(e)).toContain('เกิน 10 วินาที')
  expect(displayError(e)).toContain('Query execution cancelled: 10s statement timeout exceeded')
})

test('a fetch network failure becomes a Thai connection error with the original text', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
  const e = await api.history().catch((err) => err)
  expect(e.status).toBe(0)
  expect(displayError(e)).toContain('เชื่อมต่อเซิร์ฟเวอร์ไม่ได้')
  expect(displayError(e)).toContain('Failed to fetch')
  expect(auth.token).toBe('fixture-token')
})

test('a generic 5xx is explained in Thai; client errors keep their own text', async () => {
  respond(500, { error: 'Internal error' })
  expect(displayError(await api.history().catch((err) => err))).toMatch(/^ระบบฝั่งเซิร์ฟเวอร์ขัดข้อง.*Internal error/)
  respond(400, { error: 'Bad SQL' })
  expect(displayError(await api.execute('x').catch((err) => err))).toBe('Bad SQL')
})

function hang() {
  vi.stubGlobal('fetch', vi.fn((url, init) => new Promise((resolve, reject) => {
    init.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
  })))
}

test('a request that never answers is cut after 25 s with a Thai message for the query', async () => {
  vi.useFakeTimers()
  hang()
  const pending = api.execute('SELECT 1').catch((e) => e)
  await vi.advanceTimersByTimeAsync(24999)
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(false)
  await vi.advanceTimersByTimeAsync(1)
  const error = await pending
  expect(error).toMatchObject({ status: 0, timeout: true, path: '/api/query/execute' })
  expect(displayError(error)).toContain('คำสั่ง SQL ไม่ได้รับคำตอบ')
  expect(auth.token).toBe('fixture-token')  // a stalled request is not an auth failure
})

test('other operations get a general Thai message and creating a playground waits longer', async () => {
  vi.useFakeTimers()
  hang()
  const history = api.history().catch((e) => e)
  await vi.advanceTimersByTimeAsync(25000)
  expect(displayError(await history)).toContain('เซิร์ฟเวอร์ไม่ตอบกลับ')
  const created = api.createSession().catch((e) => e)
  await vi.advanceTimersByTimeAsync(34999)
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(false)
  await vi.advanceTimersByTimeAsync(1)
  expect(await created).toMatchObject({ timeout: true, path: '/session' })
})

test('an answered request clears its timer and a network failure is still reported as offline', async () => {
  vi.useFakeTimers()
  respond(200, { ok: true })
  await expect(api.history()).resolves.toEqual({ ok: true })
  expect(vi.getTimerCount()).toBe(0)
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
  const error = await api.history().catch((e) => e)
  expect(error).toMatchObject({ status: 0 })
  expect(error.timeout).toBeUndefined()
})
