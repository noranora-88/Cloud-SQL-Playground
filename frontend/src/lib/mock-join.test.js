import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { mockRequest } from './mock.js'

let token
beforeEach(async () => {
  const values = new Map()
  vi.stubGlobal('sessionStorage', {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  })
  token = (await mockRequest('POST', '/auth/login', { email: 'student1@test.com', password: 'Demo#2026' })).data.token
  await mockRequest('POST', '/session', {}, token)
  await mockRequest('POST', '/datasets/import', { dataset_id: 'school' }, token)
})
afterEach(() => vi.unstubAllGlobals())

test('unsupported JOIN never fabricates the exercise answer', async () => {
  const r = await mockRequest('POST', '/api/query/execute', {
    sql: 'SELECT 0 FROM enrollments e JOIN students s ON false;',
  }, token)
  expect(r.status).toBe(400)
})

test('the supported fixture JOIN accepts multiline formatting', async () => {
  const r = await mockRequest('POST', '/api/query/execute', {
    sql: 'SELECT s.name, e.course\nFROM enrollments e\nJOIN students s ON s.id = e.student_id;',
  }, token)
  expect(r.status).toBe(200)
  expect(r.data.rows).toEqual([['Anan', 'SQL Basics'], ['Benja', 'Database Design']])
})


