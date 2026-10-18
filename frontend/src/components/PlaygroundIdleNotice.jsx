import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api.js'
import { auth } from '../lib/api.js'
import { remainingSeconds } from '../lib/session.js'
import { useExpiryPrompt } from '../lib/use-expiry-prompt.js'

// History reads do not count as SQL activity. Warn there without touching the lease.
export default function PlaygroundIdleNotice() {
  const [session, setSession] = useState(null)
  const [left, setLeft] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const generation = useRef(0)
  useEffect(() => {
    let active = true
    let pending = false
    const read = async () => {
      if (pending) return
      pending = true
      const captured = generation.current
      try {
        const current = await api.getSession()
        if (active && captured === generation.current) { setSession(current); setError('') }
      } catch (e) {
        if (active && captured === generation.current && e.status === 404) setSession(null)
        else if (active && captured === generation.current && e.status !== 401 && e.status !== 403) setError('ตรวจเวลา Playground ไม่สำเร็จ ลองเปิด Editor เพื่อตรวจอีกครั้ง')
      } finally { pending = false }
    }
    read()
    const timer = setInterval(read, 15000)
    return () => { active = false; clearInterval(timer) }
  }, [])
  useEffect(() => {
    if (!session) { setLeft(null); return }
    const initial = remainingSeconds(session)
    const started = performance.now()
    const tick = () => setLeft(Math.max(0, Math.ceil(initial - (performance.now() - started) / 1000)))
    tick()
    const timer = setInterval(tick, 1000)
    return () => clearInterval(timer)
  }, [session])
  const extend = async () => {
    if (busy) return
    setBusy(true)
    generation.current += 1
    setError('')
    try {
      const updated = await api.createSession()
      generation.current += 1
      setSession(updated)
      setNotice(updated.created_at === session.created_at
        ? 'ต่อเวลา Playground แล้ว ตารางเดิมยังอยู่'
        : 'Playground เดิมถูกลบไปแล้ว สร้างพื้นที่ว่างใหม่ให้แล้ว กลับ Editor เพื่อนำเข้าชุดข้อมูล')
    } catch { setError('ต่อเวลา Playground ไม่สำเร็จ ลองอีกครั้งหรือกลับ Editor เพื่อตรวจสถานะ') }
    finally { setBusy(false) }
  }
  useExpiryPrompt({ kind: 'playground', userId: auth.userId, expiresAt: session?.expires_at,
    active: left !== null && left > 0 && left <= 300 && !busy, onContinue: extend })
  if (!error && !notice && (left === null || left > 300)) return null
  return <section aria-label="เวลา Playground" className="history-idle-notice">
    {left !== null && left <= 300 && <div className="auth-warning">
      <p role="status">{left > 0 ? 'Playground ส่วนตัวใกล้ครบ idle 30 นาที กดต่อเวลาเพื่อเก็บตารางไว้ระหว่างอ่านประวัติ' : 'Playground ครบเวลา idle แล้ว กำลังรอระบบตรวจและลบ ร่าง SQL ที่บันทึกไว้ยังอยู่'}</p>
      {left > 0 && <button disabled={busy} onClick={extend}>{busy ? 'กำลังต่อเวลา…' : 'ต่อเวลา Playground'}</button>}
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="ok" role="status">{notice}</p>}
  </section>
}
