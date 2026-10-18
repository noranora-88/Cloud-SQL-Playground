import { useEffect, useState, useSyncExternalStore } from 'react'
import { api, auth } from '../lib/api.js'
import { useExpiryPrompt } from '../lib/use-expiry-prompt.js'

export default function AuthSession() {
  const token = useSyncExternalStore(auth.subscribe, () => auth.token)
  const [warning, setWarning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    const tick = () => {
      const expiry = auth.expiresAt
      if (!expiry || !token) { setWarning(false); return }
      const left = expiry - auth.now
      if (left <= 0) { auth.expire(); return }
      setWarning(left <= 300)
    }
    tick()
    const timer = setInterval(tick, 1000)
    window.addEventListener('focus', tick)
    document.addEventListener('visibilitychange', tick)
    return () => {
      clearInterval(timer)
      window.removeEventListener('focus', tick)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [token])
  const renew = async () => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const response = await api.renewAuth()
      // A late response must not sign the user back in after logout/expiry.
      if (auth.token !== token) return
      auth.set(response.token, response.user_id, response)
      setNotice('ต่อเวลาเข้าสู่ระบบแล้ว ร่าง SQL ยังอยู่')
    } catch {
      setError('ต่อเวลาไม่สำเร็จ ลองอีกครั้งก่อนหมดเวลา หากหมดอายุให้เข้าสู่ระบบใหม่ ร่าง SQL ที่บันทึกไว้ยังอยู่')
    } finally { setBusy(false) }
  }
  const atSessionLimit = auth.sessionExpiresAt && auth.expiresAt >= auth.sessionExpiresAt
  useExpiryPrompt({ kind: atSessionLimit ? 'reauth' : 'auth', userId: auth.userId,
    expiresAt: auth.expiresAt, active: warning && !busy,
    onContinue: atSessionLimit ? () => auth.expire() : renew })
  if (!warning && !error && !notice) return null
  return <section className="auth-session" aria-label="เวลาเข้าสู่ระบบ">
    {warning && <div className="auth-warning">
      <p role="status">{atSessionLimit
        ? 'ใกล้ครบเวลาเข้าสู่ระบบรวม 24 ชั่วโมง เข้าสู่ระบบใหม่เพื่อใช้งานต่อ ร่าง SQL ที่บันทึกไว้ยังอยู่'
        : 'การเข้าสู่ระบบจะหมดอายุภายใน 5 นาที กดใช้งานต่อเพื่อต่อเวลาได้อีกไม่เกิน 2 ชั่วโมง ร่าง SQL ที่บันทึกไว้จะไม่หาย'}</p>
      <button onClick={atSessionLimit ? () => auth.expire() : renew} disabled={busy}>{busy ? 'กำลังต่อเวลา…' : atSessionLimit ? 'เข้าสู่ระบบใหม่' : 'ใช้งานต่อ'}</button>
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="ok" role="status">{notice}</p>}
  </section>
}
