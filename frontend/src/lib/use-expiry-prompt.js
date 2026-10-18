import { useEffect, useRef } from 'react'
import { auth } from './api.js'

// A banner can be outside the viewport while someone reads a long query/history.
// Native confirmation guarantees a foreground warning and a simple extension
// action. Cancel leaves the inline warning available; never renew silently.
export function useExpiryPrompt({ kind, userId, expiresAt, active, onContinue }) {
  const seen = useRef(null)
  useEffect(() => {
    const ask = () => {
      if (!active || !expiresAt || seen.current === expiresAt || document.visibilityState === 'hidden'
          || !auth.token || auth.userId !== userId || expiresAt <= auth.now
          || expiresAt - auth.now > 300) return
      const key = `sqlpg_warning_${kind === 'reauth' ? 'auth' : kind}_${userId}`
      try { if (sessionStorage.getItem(key) === String(expiresAt)) return } catch {}
      seen.current = expiresAt
      try { sessionStorage.setItem(key, expiresAt) } catch {}
      const message = kind === 'playground'
      ? 'Playground ใกล้ครบ idle 30 นาที ต่อเวลาเพื่อเก็บตารางไว้หรือไม่? ยกเลิกเพื่อกลับไปทำงานโดยยังไม่ต่อเวลา'
      : kind === 'reauth'
        ? 'ใกล้ครบเวลาเข้าสู่ระบบรวม 24 ชั่วโมง เปิดหน้าเข้าสู่ระบบใหม่หรือไม่? ร่าง SQL ที่บันทึกไว้ยังอยู่'
        : 'การเข้าสู่ระบบจะหมดอายุภายใน 5 นาที ใช้งานต่อเพื่อต่อเวลาอีกไม่เกิน 2 ชั่วโมงหรือไม่? ยกเลิกเพื่อกลับไปทำงานโดยยังไม่ต่อเวลา'
      if (window.confirm(message)) onContinue()
    }
    ask()
    window.addEventListener('focus', ask)
    document.addEventListener('visibilitychange', ask)
    return () => {
      window.removeEventListener('focus', ask)
      document.removeEventListener('visibilitychange', ask)
    }
  }, [kind, userId, expiresAt, active, onContinue])
}
