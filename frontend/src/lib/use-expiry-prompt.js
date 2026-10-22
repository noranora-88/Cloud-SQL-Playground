import { useEffect, useRef } from 'react'
import { auth } from './api.js'
import { confirmModal } from './confirm.js'

// In-app modal confirmation guarantees a clean, accessible foreground warning
// with custom Thai action buttons. Cancel leaves the inline warning available.
export function useExpiryPrompt({ kind, userId, expiresAt, active, onContinue }) {
  const seen = useRef(null)
  useEffect(() => {
    const ask = async () => {
      if (!active || !expiresAt || seen.current === expiresAt || document.visibilityState === 'hidden'
          || !auth.token || auth.userId !== userId || expiresAt <= auth.now
          || expiresAt - auth.now > 300) return
      const key = `sqlpg_warning_${kind === 'reauth' ? 'auth' : kind}_${userId}`
      try { if (sessionStorage.getItem(key) === String(expiresAt)) return } catch {}
      seen.current = expiresAt
      try { sessionStorage.setItem(key, expiresAt) } catch {}
      const title = kind === 'playground'
        ? 'Playground ใกล้หมดเวลา'
        : kind === 'reauth'
          ? 'ครบเวลาเข้าสู่ระบบ 24 ชั่วโมง'
          : 'การเข้าสู่ระบบใกล้หมดอายุ'
      const message = kind === 'playground'
        ? 'Playground ใกล้ครบ idle 30 นาที ต้องการต่อเวลาเพื่อเก็บตารางไว้หรือไม่?'
        : kind === 'reauth'
          ? 'ใกล้ครบเวลาเข้าสู่ระบบรวม 24 ชั่วโมง เปิดหน้าเข้าสู่ระบบใหม่หรือไม่? ร่าง SQL ที่บันทึกไว้ยังอยู่'
          : 'การเข้าสู่ระบบจะหมดอายุภายใน 5 นาที ต้องการต่อเวลาใช้งานต่ออีกไม่เกิน 2 ชั่วโมงหรือไม่?'
      const confirmed = await confirmModal({
        title,
        message,
        confirmText: kind === 'reauth' ? 'เข้าสู่ระบบใหม่' : 'ต่อเวลาการใช้งาน',
        cancelText: 'ปิด',
      })
      if (confirmed) onContinue()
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
