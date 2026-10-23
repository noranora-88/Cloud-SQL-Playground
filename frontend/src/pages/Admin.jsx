import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, auth, displayError } from '../lib/api.js'

const date = (value) => value ? new Date(Number(value) * 1000).toLocaleString('th-TH') : '—'
const columns = {
  users: [['email', 'อีเมล'], ['user_id', 'รหัสผู้ใช้'], ['role', 'สิทธิ์'], ['status', 'สถานะบัญชี']],
  playgrounds: [['user_id', 'เจ้าของ (รหัสผู้ใช้)'], ['database_name', 'Database'], ['status', 'สถานะ'], ['last_active_at', 'ใช้งานล่าสุด']],
}

export default function Admin() {
  const [tab, setTab] = useState('users')
  const [items, setItems] = useState([])
  const [cursor, setCursor] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [denied, setDenied] = useState(auth.role !== 'admin')
  const [loaded, setLoaded] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [createError, setCreateError] = useState('')
  const [notice, setNotice] = useState('')
  const savingRef = useRef(false)
  const sequence = useRef(0)
  const failedCursor = useRef(null)

  async function load(next = null) {
    const request = ++sequence.current
    failedCursor.current = next
    setBusy(true); setError('')
    try {
      const data = await (tab === 'users' ? api.adminUsers(next) : api.adminPlaygrounds(next))
      if (request !== sequence.current) return
      setItems((previous) => next ? [...new Map([...previous, ...data.items].map((item) => [item.email || item.user_id, item])).values()] : data.items)
      setCursor(data.next_cursor); setLoaded(true)
    } catch (e) {
      if (request !== sequence.current) return
      if (e.status === 403) { setDenied(true); setItems([]); setCursor(null) }
      else setError(displayError(e))
    } finally {
      if (request === sequence.current) setBusy(false)
    }
  }

  useEffect(() => {
    setItems([]); setCursor(null); setLoaded(false)
    if (auth.role === 'admin') load()
    return () => { sequence.current++ }
  }, [tab])

  async function createUser(event) {
    event.preventDefault()
    if (savingRef.current) return
    savingRef.current = true
    setSaving(true); setCreateError(''); setNotice('')
    try {
      const { user } = await api.adminCreateUser(email, password)
      // Preserve the known new account even when a subsequent eventually consistent scan is stale.
      sequence.current++; setBusy(false)
      setItems((previous) => [user, ...previous.filter((u) => u.email !== user.email)])
      setLoaded(true); setEmail(''); setNotice(`สร้างบัญชี ${user.email} สำเร็จ`)
    } catch (e) {
      if (e.status === 403) { setDenied(true); setItems([]); setCursor(null); sequence.current++ }
      else setCreateError(displayError(e))
    } finally {
      setPassword(''); setSaving(false); savingRef.current = false
    }
  }

  if (denied) return <main className="page admin-page" id="main-content"><h1>ไม่มีสิทธิ์เข้าถึง</h1><p role="alert">หน้านี้สำหรับผู้ดูแลระบบเท่านั้น</p><Link to="/">กลับไปที่ Editor</Link></main>

  return <main className="page admin-page" id="main-content">
    <div className="admin-heading"><div><p className="small muted">ผู้ดูแลระบบ</p><h1>Admin Dashboard</h1><p className="muted">ดูบัญชีผู้ใช้และสถานะ Playground</p></div>
      <button className="secondary" disabled={busy || saving} onClick={() => load()}>รีเฟรชข้อมูล</button></div>
    <div className="admin-tabs" role="group" aria-label="ข้อมูลผู้ดูแลระบบ">
      <button disabled={saving} className={tab === 'users' ? '' : 'secondary'} aria-pressed={tab === 'users'} onClick={() => setTab('users')}>ผู้ใช้</button>
      <button disabled={saving} className={tab === 'playgrounds' ? '' : 'secondary'} aria-pressed={tab === 'playgrounds'} onClick={() => setTab('playgrounds')}>Playgrounds</button>
    </div>
    {tab === 'users' && <section className="admin-panel admin-create" aria-label="เพิ่มผู้ใช้">
      <h2>เพิ่มผู้ใช้</h2><p className="muted">บัญชีใหม่จะได้รับสิทธิ์ Student</p>
      <form className="admin-create-form" onSubmit={createUser}>
        <label>อีเมลผู้ใช้ใหม่<input type="email" maxLength={254} required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} disabled={saving} /></label>
        <label>รหัสผ่านเริ่มต้น<input type="password" minLength={8} maxLength={128} required autoComplete="new-password" aria-describedby="admin-password-help" value={password} onChange={(e) => setPassword(e.target.value)} disabled={saving} /></label>
        <button type="submit" disabled={saving || busy}>{saving ? 'กำลังสร้างบัญชี…' : 'สร้างผู้ใช้'}</button>
      </form><p className="small muted" id="admin-password-help">รหัสผ่าน 8–128 ตัวอักษร ส่งให้เจ้าของบัญชีผ่านช่องทางที่เหมาะสม</p>
      {createError && <p className="error" role="alert">{createError}</p>}
      {notice && <p className="ok" role="status">{notice}</p>}
    </section>}
    <section className="admin-panel" aria-label={tab === 'users' ? 'รายชื่อผู้ใช้' : 'รายการ Playground'} aria-busy={busy}>
      <h2>{tab === 'users' ? 'รายชื่อผู้ใช้' : 'รายการ Playground'}</h2>
      {error && <div className="error" role="alert"><p>{error}</p><button className="secondary" disabled={busy} onClick={() => load(failedCursor.current)}>ลองอีกครั้ง</button></div>}
      {busy && <p role="status">กำลังโหลดข้อมูล…</p>}
      {loaded && !busy && !error && items.length === 0 && <p role="status">{cursor ? 'ยังไม่มีรายการที่แสดงได้ในหน้านี้ กดโหลดหน้าถัดไป' : 'ไม่พบข้อมูล'}</p>}
      {items.length > 0 && <div className="table-wrap" role="region" aria-label="ตารางข้อมูล Admin" tabIndex={0}><table>
        <thead><tr>{columns[tab].map(([key, label]) => <th scope="col" key={key}>{label}</th>)}</tr></thead>
        <tbody>{items.map((item) => <tr key={tab === 'users' ? item.email : item.user_id}>
          {columns[tab].map(([key]) => <td key={key}>{key === 'last_active_at' ? date(item[key])
            : key === 'status' && tab === 'users' ? (item.enabled === false ? 'DISABLED' : item.status || 'ไม่ระบุ')
              : item[key] || '—'}</td>)}
        </tr>)}</tbody>
      </table></div>}
      <div className="admin-pagination"><span className="muted">แสดงแล้ว {items.length} รายการ{cursor ? ' · ยังมีหน้าถัดไป' : ''}</span>
        {cursor && <button className="secondary" disabled={busy || saving} onClick={() => load(cursor)}>โหลดหน้าถัดไป</button>}</div>
    </section>
  </main>
}
