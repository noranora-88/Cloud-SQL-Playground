import { afterAll, beforeAll, expect, test, vi } from 'vitest'

const values = new Map()

beforeAll(() => {
  vi.stubEnv('VITE_USE_MOCK', 'true')
  vi.stubGlobal('sessionStorage', {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  })
})

afterAll(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

test('a playground is created only on request and can be created again after deletion', async () => {
  const { api, auth } = await import('./api.js')
  const { token } = await api.login('student1@test.com', 'Demo#2026')
  auth.set(token)

  await expect(api.getSession()).rejects.toMatchObject({ status: 404 })
  // Like the real API: nothing to delete is a 404, not a success.
  await expect(api.deleteSession()).rejects.toMatchObject({ status: 404, body: { error: 'No active playground found' } })

  const created = await api.createSession()
  expect(created.status).toBe('ACTIVE')
  expect(created.expires_at).toBeGreaterThan(created.last_active_at)

  await api.deleteSession()
  await expect(api.getSession()).rejects.toMatchObject({ status: 404 })
  expect((await api.createSession()).status).toBe('ACTIVE')
  auth.clear()
})

test('the dev server uses the mock unless it is switched off', async () => {
  const { mockEnabled } = await import('./api.js')
  expect(mockEnabled({ DEV: true })).toBe(true)
  expect(mockEnabled({ DEV: true, VITE_USE_MOCK: 'true' })).toBe(true)
  expect(mockEnabled({ DEV: true, VITE_USE_MOCK: 'false' })).toBe(false)
})

test('a production build uses the real API unless the mock is asked for', async () => {
  const { mockEnabled } = await import('./api.js')
  expect(mockEnabled({ DEV: false })).toBe(false)
  expect(mockEnabled({ DEV: false, VITE_USE_MOCK: 'false' })).toBe(false)
  expect(mockEnabled({ DEV: false, VITE_USE_MOCK: 'true' })).toBe(true)
})
