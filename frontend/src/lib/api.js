// The dev server uses the local mock unless VITE_USE_MOCK=false.
// A production build uses the real API unless VITE_USE_MOCK=true: a deployed site must never
// fall back to mock data, where the demo accounts log in without a server.
import { mockRequest } from './mock.js'

export const mockEnabled = (env) => env.VITE_USE_MOCK === 'true' || (Boolean(env.DEV) && env.VITE_USE_MOCK !== 'false')

const BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')
export const USE_MOCK = mockEnabled(import.meta.env)
// The API Gateway answers within 29 s and a query is cut after 12 s (the Router itself after 15 s), so a request that has been
// silent for longer than this is stuck. Creating a playground and loading data may take longer.
const REQUEST_TIMEOUT_MS = 25000
const SLOW_REQUEST_TIMEOUT_MS = 35000
const SLOW_PATHS = ['/session', '/datasets/import', '/api/dataset/reset']
const TOKEN_KEY = 'sqlpg_token'
const listeners = new Set()
const notifyAuth = () => listeners.forEach((listener) => listener())

// A display hint only. Server signature/expiry validation remains authoritative.
export function tokenExpiry(token) {
  const mock = /^mock\.[a-f0-9]{12}\.(\d+)(?:\.\d+)?$/.exec(token || '')
  if (mock) return Number(mock[1])
  try {
    const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const exp = JSON.parse(atob(payload)).exp
    return Number.isFinite(exp) && exp > 0 ? exp : null
  } catch { return null }
}

export const auth = {
  get token() { return sessionStorage.getItem(TOKEN_KEY) },
  get userId() { return sessionStorage.getItem('sqlpg_user_id') },
  get role() { return sessionStorage.getItem('sqlpg_role') },
  get expiresAt() { return tokenExpiry(this.token) || Number(sessionStorage.getItem('sqlpg_auth_expires_at')) || null },
  get sessionExpiresAt() { return Number(sessionStorage.getItem('sqlpg_auth_session_expires_at')) || null },
  get now() { return Date.now() / 1000 + (Number(sessionStorage.getItem('sqlpg_auth_clock_offset')) || 0) },
  set(token, userId, timing = {}) {
    if (typeof timing === 'string') timing = { role: timing }
    sessionStorage.setItem(TOKEN_KEY, token)
    if (userId) sessionStorage.setItem('sqlpg_user_id', userId)
    else sessionStorage.removeItem('sqlpg_user_id')
    if (timing.role) sessionStorage.setItem('sqlpg_role', timing.role)
    else sessionStorage.removeItem('sqlpg_role')
    const expires = Number(timing.expires_at) || tokenExpiry(token)
    if (expires) sessionStorage.setItem('sqlpg_auth_expires_at', expires)
    else sessionStorage.removeItem('sqlpg_auth_expires_at')
    if (Number.isFinite(timing.server_time)) sessionStorage.setItem('sqlpg_auth_clock_offset', timing.server_time - Date.now() / 1000)
    else sessionStorage.removeItem('sqlpg_auth_clock_offset')
    if (Number.isFinite(timing.session_expires_at)) sessionStorage.setItem('sqlpg_auth_session_expires_at', timing.session_expires_at)
    else sessionStorage.removeItem('sqlpg_auth_session_expires_at')
    notifyAuth()
  },
  clear() {
    for (const key of [TOKEN_KEY, 'sqlpg_user_id', 'sqlpg_role', 'sqlpg_auth_expires_at', 'sqlpg_auth_clock_offset', 'sqlpg_auth_session_expires_at']) sessionStorage.removeItem(key)
    notifyAuth()
  },
  expire() {
    sessionStorage.setItem('sqlpg_auth_notice', 'expired')
    if (typeof window !== 'undefined' && ['/', '/history'].includes(window.location.pathname)) {
      sessionStorage.setItem('sqlpg_auth_return', window.location.pathname)
    }
    this.clear()
  },
  subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener) },
}

// Router error codes that the user can act on, in the UI language.
const CODE_MESSAGES = {
  SESSION_UNAVAILABLE: 'Playground ยังไม่พร้อมใช้งานตอนนี้ รอสักครู่แล้วลองอีกครั้ง',
}

// Normalize the four error shapes documented in docs/api.md.
export function errorMessage(body, status) {
  if (!body) return `HTTP ${status}`
  const e = body.error
  if (e && typeof e === 'object') return CODE_MESSAGES[e.code] || e.message || e.code || `HTTP ${status}`
  return e || body.message || `HTTP ${status}`
}

export class ApiError extends Error {
  constructor(status, body) {
    super(errorMessage(body, status))
    this.status = status
    this.body = body
  }
}

// Thai explanation for errors users commonly hit. The original text stays appended so
// a database diagnostic is never lost.
export function displayError(e) {
  const original = (e && e.message) || ''
  if (!e || typeof e !== 'object') return String(e || '')
  let thai = ''
  if (e.timeout) {
    thai = e.path === '/api/query/execute'
      ? 'คำสั่ง SQL ไม่ได้รับคำตอบจากเซิร์ฟเวอร์ภายในเวลาที่กำหนด ลองจำกัดแถวด้วย WHERE หรือ LIMIT แล้วรันใหม่'
      : 'เซิร์ฟเวอร์ไม่ตอบกลับภายในเวลาที่กำหนด ลองอีกครั้งในอีกสักครู่'
    return thai
  }
  if (e.status === 408 || /statement timeout|SQLSTATE 57014|57014/i.test(original) || e.body?.error?.code === '57014') {
    thai = 'คำสั่ง SQL ใช้เวลานานเกิน 10 วินาทีจึงถูกยกเลิก ลองจำกัดแถวด้วย WHERE หรือ LIMIT แล้วรันใหม่'
  } else if (e.status === 0) {
    thai = 'เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ ตรวจอินเทอร์เน็ตแล้วลองอีกครั้ง'
  } else if (e.status >= 500) {
    thai = 'ระบบฝั่งเซิร์ฟเวอร์ขัดข้องชั่วคราว ลองอีกครั้งในอีกสักครู่'
  }
  if (!thai || thai === original) return original
  return original ? `${thai} (ข้อความเดิม: ${original})` : thai
}

async function request(method, path, body, retried = false) {
  // The token this request is sent with; a late rejection must not expire a newer one.
  const sentToken = auth.token
  let status, data
  if (USE_MOCK) {
    ;({ status, data } = await mockRequest(method, path, body, auth.token))
  } else {
    if (!BASE) throw new Error('Set VITE_API_BASE when VITE_USE_MOCK=false')
    const headers = { 'content-type': 'application/json' }
    if (auth.token) headers.authorization = `Bearer ${auth.token}`
    const controller = new AbortController()
    const limit = SLOW_PATHS.includes(path) && method !== 'GET' ? SLOW_REQUEST_TIMEOUT_MS : REQUEST_TIMEOUT_MS
    const timer = setTimeout(() => controller.abort(), limit)
    let res
    try {
      res = await fetch(BASE + path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      })
      status = res.status
      data = await res.json().catch(() => null)
    } catch (e) {
      if (controller.signal.aborted) {
        const timeout = new ApiError(0, { error: 'Request timed out' })
        timeout.timeout = true
        timeout.path = path
        throw timeout
      }
      if (e instanceof TypeError) throw new ApiError(0, { error: e.message || 'Failed to fetch' })
      throw e
    } finally {
      clearTimeout(timer)
    }
  }
  // A lease conflict means the request did not run, so one retry is safe.
  if (status === 409 && data?.error?.code === 'SESSION_UNAVAILABLE' && !retried) {
    await new Promise((r) => setTimeout(r, 1500))
    return request(method, path, body, true)
  }
  // Gateway's generic Forbidden is an auth failure. A sandbox SQL 403 is not.
  const rejectedToken = status === 401 ||
    (status === 403 && data?.message === 'Forbidden' && !data?.error)
  if (rejectedToken && path !== '/auth/login' && sentToken && auth.token === sentToken) {
    auth.expire()
  }
  if (status >= 400) throw new ApiError(status, data)
  return data
}

export const api = {
  adminUsers: (cursor) => request('GET', '/admin/users' + (cursor ? `?cursor=${encodeURIComponent(cursor)}` : '')),
  adminCreateUser: (email, password) => request('POST', '/admin/users', { email, password }),
  adminPlaygrounds: (cursor) => request('GET', '/admin/playgrounds' + (cursor ? `?cursor=${encodeURIComponent(cursor)}` : '')),
  login: (email, password) => request('POST', '/auth/login', { email, password }),
  renewAuth: () => request('POST', '/auth/renew'),
  register: (email, password) => request('POST', '/auth/register', { email, password }),
  createSession: () => request('POST', '/session'),
  getSession: () => request('GET', '/session'),
  deleteSession: () => request('DELETE', '/session'),
  datasets: () => request('GET', '/datasets'),
  importDataset: (dataset_id) => request('POST', '/datasets/import', { dataset_id }),
  resetDataset: (dataset_id) => request('POST', '/api/dataset/reset', { dataset_id }),
  metadata: () => request('GET', '/api/schema/metadata'),
  execute: (sql, explain = false) => request('POST', '/api/query/execute', { sql, explain }),
  history: (limit = 30) => request('GET', `/api/query/history?limit=${limit}`),
  share: (payload) => request('POST', '/api/playground/share', payload),
  getShare: (id) => request('GET', `/api/playground/share?id=${encodeURIComponent(id)}`),
}
