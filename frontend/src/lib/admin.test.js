import { afterAll, beforeAll, expect, test, vi } from 'vitest'

beforeAll(() => {
  vi.stubEnv('VITE_USE_MOCK', 'true')
  const data = new Map()
  vi.stubGlobal('sessionStorage', {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => data.set(k, v),
    removeItem: (k) => data.delete(k),
  })
})
afterAll(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals() })

test('student cannot use admin API even after changing the client role hint', async () => {
  const { api, auth } = await import('./api.js')
  const login = await api.login('student1@test.com', 'Demo#2026')
  auth.set(login.token, login.user_id, 'admin')
  await expect(api.adminUsers()).rejects.toMatchObject({ status: 403 })
  await expect(api.adminPlaygrounds()).rejects.toMatchObject({ status: 403 })
  expect(auth.token).toBe(login.token) // Forbidden is not token expiry.
})

test('admin lists safe data without creating a playground and logout clears role', async () => {
  const { api, auth } = await import('./api.js')
  const login = await api.login('admin@test.com', 'Demo#2026')
  auth.set(login.token, login.user_id, login.role)
  const users = await api.adminUsers()
  expect(users.items.some((u) => u.role === 'admin')).toBe(true)
  expect(JSON.stringify(users)).not.toMatch(/password|salt|hash/)
  expect(await api.adminPlaygrounds()).toEqual({ items: [], next_cursor: null })
  auth.clear()
  expect(auth.role).toBeNull()
})

test('admin creates a student, duplicate fails and new credentials can login', async () => {
  const { api, auth } = await import('./api.js')
  const login = await api.login('admin@test.com', 'Demo#2026')
  auth.set(login.token, login.user_id, login.role)
  const created = await api.adminCreateUser(' NEW@Example.com ', 'Example#2026')
  expect(created.user).toMatchObject({ email: 'new@example.com', role: 'student' })
  expect(JSON.stringify(created)).not.toContain('Example#2026')
  await expect(api.adminCreateUser('new@example.com', 'Other#2026')).rejects.toMatchObject({ status: 409 })
  const student = await api.login('new@example.com', 'Example#2026')
  auth.set(student.token, student.user_id, student.role)
  await expect(api.adminCreateUser('other@example.com', 'Example#2026')).rejects.toMatchObject({ status: 403 })
  auth.clear()
})

test('admin login and renewal preserve role together with auth timing', async () => {
  const { api, auth } = await import('./api.js')
  const login = await api.login('admin@test.com', 'Demo#2026')
  auth.set(login.token, login.user_id, login)
  expect(auth.role).toBe('admin')
  expect(auth.expiresAt).toBe(login.expires_at)
  expect(auth.sessionExpiresAt).toBe(login.session_expires_at)
  const renewed = await api.renewAuth()
  auth.set(renewed.token, renewed.user_id, renewed)
  expect(auth.role).toBe('admin')
  expect(auth.sessionExpiresAt).toBe(login.session_expires_at)
  expect((await api.adminUsers()).items.length).toBeGreaterThan(0)
  auth.clear()
  expect(auth.role).toBeNull()
  expect(auth.expiresAt).toBeNull()
})
