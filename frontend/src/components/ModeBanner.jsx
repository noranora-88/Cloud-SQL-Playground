import { USE_MOCK } from '../lib/api.js'

export default function ModeBanner() {
  return <div className={`mode-banner ${USE_MOCK ? 'mock-mode' : 'live-mode'}`} role="note">
    {USE_MOCK
      ? 'โหมดฝึกด้วยข้อมูลจำลอง · ไม่เชื่อมต่อ AWS · ผล SQL และเวลาหมดอายุใช้เพื่อซ้อมหน้าเว็บ'
      : 'โหมด API จริง · คำสั่งสร้าง รีเซ็ต และลบ Playground มีผลกับข้อมูลของคุณ'}
  </div>
}
