import { expect, test } from 'vitest'
import { formatCountdown, isIdleWarning, remainingSeconds } from './session.js'

test('uses server time despite a different browser clock and clamps expired sessions', () => {
  const session = { expires_at: 2800, warning_at: 2500, server_time: 1000 }
  expect(remainingSeconds(session)).toBe(1800)
  expect(remainingSeconds(session, 3000)).toBe(0)
  expect(isIdleWarning(session, 301)).toBe(false)
  expect(isIdleWarning(session, 300)).toBe(true)
  expect(formatCountdown(300)).toBe('5:00')
})

test('supports a response without explicit expiry or warning fields', () => {
  const session = { last_active_at: 1000, idle_minutes: 30, server_time: 2000 }
  expect(remainingSeconds(session)).toBe(800)
  expect(isIdleWarning(session, 299)).toBe(true)
  expect(remainingSeconds(null)).toBe(null)
})
