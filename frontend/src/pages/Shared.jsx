import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api.js'
import ModeBanner from '../components/ModeBanner.jsx'

// Public share pages do not require a login.
export default function Shared() {
  const { id } = useParams()
  return <SharedSnapshot key={id} id={id} />
}

function shareError(status) {
  if (status === 404) return { message: 'ไม่พบ SQL ที่แชร์ ตรวจสอบว่าลิงก์ถูกต้องและยังใช้งานได้', retryable: false }
  if (status === 401 || status === 403) return { message: 'ไม่สามารถเปิด SQL ที่แชร์นี้ได้ ขอให้ผู้แชร์ตรวจสอบลิงก์และสิทธิ์การเข้าถึง', retryable: false }
  if (status === 429) return { message: 'มีคำขอมากเกินไป รอสักครู่แล้วลองโหลดอีกครั้ง', retryable: true }
  return { message: 'โหลด SQL ที่แชร์ไม่สำเร็จ ตรวจสอบการเชื่อมต่อแล้วลองอีกครั้ง', retryable: true }
}

function SharedSnapshot({ id }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    setData(null)
    setError(null)
    setLoading(true)
    // Bound the loading state. Late responses cannot overwrite a retry or another share.
    const timeout = setTimeout(() => {
      active = false
      setError({ message: 'โหลด SQL ที่แชร์นานเกินไป ตรวจสอบการเชื่อมต่อแล้วลองอีกครั้ง', retryable: true })
      setLoading(false)
    }, 15000)
    api.getShare(id).then((result) => {
      if (!active) return
      clearTimeout(timeout)
      setData(result)
      setLoading(false)
    }).catch((e) => {
      if (!active) return
      clearTimeout(timeout)
      setError(shareError(e.status))
      setLoading(false)
    })
    return () => { active = false; clearTimeout(timeout) }
  }, [id, attempt])

  return (
    <main className="page shared-page" aria-labelledby="shared-title">
      <ModeBanner />
      <h1 id="shared-title">{data?.title || 'SQL ที่แชร์'}</h1>
      <p className="muted" role="status" aria-live="polite" aria-atomic="true">
        {loading ? 'กำลังโหลด SQL ที่แชร์…' : data ? 'โหลด SQL ที่แชร์แล้ว' : ''}
      </p>
      {error && <div role="alert"><p className="error">{error.message}</p></div>}
      {error?.retryable && <button className="secondary" onClick={() => setAttempt((value) => value + 1)}>ลองโหลดอีกครั้ง</button>}
      {data && (
        <>
          {data.description && <p>{data.description}</p>}
          <p className="muted small">ชุดข้อมูลที่ผู้แชร์เลือก: {data.dataset_id}</p>
          <pre className="explain">{data.sql}</pre>
        </>
      )}
      <p><Link to="/login">เข้าสู่ระบบเพื่อลองรัน</Link></p>
    </main>
  )
}
