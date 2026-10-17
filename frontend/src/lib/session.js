export function remainingSeconds(session, time = session?.server_time ?? Date.now() / 1000) {
  if (!session) return null
  const expiry = session.expires_at ?? session.last_active_at + session.idle_minutes * 60
  return Math.max(0, Math.ceil(expiry - time))
}

export function isIdleWarning(session, left) {
  if (!session || left === null) return false
  const expiry = session.expires_at ?? session.last_active_at + session.idle_minutes * 60
  return left <= expiry - (session.warning_at ?? expiry - 300)
}

export function formatCountdown(seconds) {
  if (seconds === null) return '—'
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}
