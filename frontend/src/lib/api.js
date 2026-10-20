// The dev server uses the local mock unless VITE_USE_MOCK=false.
// A production build uses the real API unless VITE_USE_MOCK=true: a deployed site must never
// fall back to mock data, where the demo accounts log in without a server.
import { mockRequest } from './mock.js'

export const mockEnabled = (env) => env.VITE_USE_MOCK === 'true' || (Boolean(env.DEV) && env.VITE_USE_MOCK !== 'false')

const BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')
export const USE_MOCK = mockEnabled(import.meta.env)
const TOKEN_KEY = 'sqlpg_token'
const listeners = new Set()
const notifyAuth = () => listeners.forEach((listener) => listener())

export const auth = {
  get token() { return sessionStorage.getItem(TOKEN_KEY) },
  get userId() { return sessionStorage.getItem('sqlpg_user_id') },
  get role() { return sessionStorage.getItem('sqlpg_role') },
  set(token, userId, role) {
    sessionStorage.setItem(TOKEN_KEY, token)
    if (userId) sessionStorage.setItem('sqlpg_user_id', userId)
    else sessionStorage.removeItem('sqlpg_user_id')
    if (role) sessionStorage.setItem('sqlpg_role', role)
    else sessionStorage.removeItem('sqlpg_role')
    notifyAuth()
  },
  clear() { sessionStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem('sqlpg_user_id'); sessionStorage.removeItem('sqlpg_role'); notifyAuth() },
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

async function request(method, path, body, retried = false) {
  let status, data
  if (USE_MOCK) {
    ;({ status, data } = await mockRequest(method, path, body, auth.token))
  } else {
    if (!BASE) throw new Error('Set VITE_API_BASE when VITE_USE_MOCK=false')
    const headers = { 'content-type': 'application/json' }
    if (auth.token) headers.authorization = `Bearer ${auth.token}`
    const res = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    status = res.status
    data = await res.json().catch(() => null)
  }
  // A lease conflict means the request did not run, so one retry is safe.
  if (status === 409 && data?.error?.code === 'SESSION_UNAVAILABLE' && !retried) {
    await new Promise((r) => setTimeout(r, 1500))
    return request(method, path, body, true)
  }
  // Gateway's generic Forbidden is an auth failure. A sandbox SQL 403 is not.
  const rejectedToken = status === 401 ||
    (status === 403 && data?.message === 'Forbidden' && !data?.error)
  if (rejectedToken && path !== '/auth/login' && auth.token) {
    sessionStorage.setItem('sqlpg_auth_notice', 'expired')
    auth.clear()
  }
  if (status >= 400) throw new ApiError(status, data)
  return data
}

export const api = {
  adminUsers: (cursor) => request('GET', '/admin/users' + (cursor ? `?cursor=${encodeURIComponent(cursor)}` : '')),
  adminCreateUser: (email, password) => request('POST', '/admin/users', { email, password }),
  adminPlaygrounds: (cursor) => request('GET', '/admin/playgrounds' + (cursor ? `?cursor=${encodeURIComponent(cursor)}` : '')),
  login: (email, password) => request('POST', '/auth/login', { email, password }),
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
