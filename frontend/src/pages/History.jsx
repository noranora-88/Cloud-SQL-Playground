import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, displayError } from '../lib/api.js'
import PlaygroundIdleNotice from '../components/PlaygroundIdleNotice.jsx'

export default function History() {
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.history().then((r) => setItems(r.history)).catch((e) => setError(displayError(e)))
  }, [])

  return (
    <main id="main-content" className="page" tabIndex={-1}>
      <h1>ประวัติ Query</h1>
      <PlaygroundIdleNotice />
      <p className="muted">“ใช้ SQL นี้” เปิดคำสั่งใน Editor เพื่อแก้ไขหรือรันเอง ยังไม่รันอัตโนมัติ</p>
      {!items && !error && <p role="status">กำลังโหลดประวัติ…</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {items && items.length === 0 && <div>
        <p className="muted">ยังไม่มีประวัติ คำสั่งที่ส่งรันจะแสดงที่นี่ ทั้งครั้งที่สำเร็จและเกิดข้อผิดพลาด</p>
        <p>เริ่มที่ Editor สร้าง Playground และนำเข้าชุดข้อมูลหากยังไม่มี แล้วเขียน SQL และกด “รัน SQL”</p>
        <Link to="/">ไป Editor เพื่อเริ่มรัน SQL</Link>
      </div>}
      {items?.length > 0 && (
        <div className="table-wrap history-wrap" role="region" aria-label="รายการประวัติ Query" tabIndex={0}>
          <table className="history-table" role="table" aria-label="ประวัติ Query">
            <thead role="rowgroup"><tr role="row"><th scope="col" role="columnheader">เวลา</th><th scope="col" role="columnheader">SQL</th><th scope="col" role="columnheader">สถานะ</th><th scope="col" role="columnheader">แถว</th><th scope="col" role="columnheader">ms</th><th scope="col" role="columnheader">นำกลับไปใช้</th></tr></thead>
            <tbody role="rowgroup">
              {items.map((h) => (
                <tr key={h.query_id} role="row">
                  <td role="cell" className="history-time"><span className="history-label" aria-hidden="true">เวลา</span>{new Date(h.executed_at * 1000).toLocaleString('th-TH')}</td>
                  <td role="cell" className="history-sql"><span className="history-label" aria-hidden="true">SQL</span><code>{h.sql}</code>{h.error && <div className="error small">{h.error}</div>}</td>
                  <td role="cell" className="history-status"><span className="history-label" aria-hidden="true">สถานะ</span><span className={`badge ${h.status.toLowerCase()}`}>{h.status}</span></td>
                  <td role="cell"><span className="history-label" aria-hidden="true">แถว</span>{h.row_count ?? '-'}</td>
                  <td role="cell"><span className="history-label" aria-hidden="true">ms</span>{h.execution_time_ms}</td>
                  <td role="cell" className="history-action"><Link to="/" state={{ sql: h.sql, ran: h.status === 'SUCCESS' }}>ใช้ SQL นี้</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  )
}
