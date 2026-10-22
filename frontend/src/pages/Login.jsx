import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, auth, USE_MOCK } from '../lib/api.js'
import ModeBanner from '../components/ModeBanner.jsx'
import Icon from '../components/Icon.jsx'

const ENABLE_REGISTER = import.meta.env.VITE_ENABLE_REGISTER === 'true'

export default function Login() {
  const navigate = useNavigate()
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState(() => {
    return sessionStorage.getItem('sqlpg_auth_notice') === 'expired'
      ? 'การเข้าสู่ระบบหมดอายุหรือยืนยันตัวตนไม่ได้ เข้าสู่ระบบอีกครั้งเพื่อใช้งานต่อ' : ''
  })
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setInfo('')
    setBusy(true)
    try {
      if (ENABLE_REGISTER && mode === 'register') {
        await api.register(email, password)
        setMode('login')
        setInfo('สมัครสำเร็จ เข้าสู่ระบบได้เลย')
      } else {
        const response = await api.login(email, password)
        const { token, user_id, role } = response
        sessionStorage.removeItem('sqlpg_auth_notice')
        auth.set(token, user_id, response)
        const returnTo = sessionStorage.getItem('sqlpg_auth_return')
        sessionStorage.removeItem('sqlpg_auth_return')
        navigate(role === 'admin' ? '/admin' : returnTo === '/history' ? '/history' : '/')
      }
    } catch (err) {
      // Registration remains optional until its API route is deployed.
      setError(mode === 'register' && err.status === 404 ? 'ระบบสมัครสมาชิกยังไม่เปิดใช้งาน'
        : mode === 'login' && err.status === 401 ? 'อีเมลหรือรหัสผ่านไม่ถูกต้อง ตรวจสอบแล้วลองใหม่' : err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <section className="login-story" aria-label="เกี่ยวกับ Cloud SQL Playground">
        <div className="brand"><span className="brand-mark"><Icon name="database" size={25} /></span><strong>Cloud SQL<span>Playground</span></strong></div>
        <div className="login-story-body"><h2>พื้นที่ทดลอง SQL<br />ของคุณเอง</h2><p>สร้าง Playground เลือกชุดข้อมูล แล้วลองเขียน query ดูผลลัพธ์และความสัมพันธ์ของตารางในที่เดียว</p>
          <div className="query-preview"><div><Icon name="code" size={16} /><span>ตัวอย่าง query</span></div><pre><span>SELECT</span> *<br /><span>FROM</span> students<br /><span>LIMIT</span> 5;</pre><footer>Editor · History · ER diagram</footer></div>
        </div>
        <p className="story-foot">ฝึกจากข้อมูลตัวอย่าง เก็บผลลัพธ์ด้วย CSV</p>
      </section>
      <div className="login-form-area">
      <form onSubmit={submit} className="card">
        <h1>Cloud SQL Playground</h1>
        <p className="muted">{mode === 'login' ? 'เข้าสู่ระบบเพื่อเริ่มเล่น SQL' : 'สมัครสมาชิกนักเรียน'}</p>
        <ModeBanner />
        <p className="small muted">เข้าสู่ระบบครั้งละไม่เกิน 2 ชั่วโมง มีปุ่มต่อเวลาก่อนหมดอายุ 5 นาที เมื่อครบ 24 ชั่วโมงต้องเข้าสู่ระบบใหม่ ร่าง SQL ที่บันทึกไว้ยังอยู่</p>
        {USE_MOCK && <p className="mock-credentials small">บัญชีจำลอง: student1@test.com หรือ student2@test.com<br />รหัสผ่าน: Demo#2026</p>}
        <label>
          อีเมล
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" />
        </label>
        <label>
          รหัสผ่าน
          <div className="password-input-wrap">
            <input
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={mode === 'register' ? 8 : undefined}
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
            />
            <button
              type="button"
              className="password-toggle"
              aria-label={showPassword ? 'ซ่อนรหัสผ่าน' : 'แสดงรหัสผ่าน'}
              title={showPassword ? 'ซ่อนรหัสผ่าน' : 'แสดงรหัสผ่าน'}
              onClick={() => setShowPassword((prev) => !prev)}
            >
              <Icon name={showPassword ? 'eyeOff' : 'eye'} size={18} />
            </button>
          </div>
        </label>
        {mode === 'register' && <p className="muted small">รหัสผ่านอย่างน้อย 8 ตัวอักษร</p>}
        {error && <p className="error" role="alert">{error}</p>}
        {info && <p className="ok" role="status">{info}</p>}
        <button type="submit" className="login-submit" disabled={busy}>
          {busy ? (mode === 'login' ? 'กำลังเข้าสู่ระบบ…' : 'กำลังสมัครสมาชิก…') : mode === 'login' ? 'เข้าสู่ระบบ' : 'สมัครสมาชิก'}
        </button>
        {ENABLE_REGISTER && (
          <button type="button" className="link" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); setInfo('') }}>
            {mode === 'login' ? 'ยังไม่มีบัญชี? สมัครสมาชิก' : 'มีบัญชีแล้ว? เข้าสู่ระบบ'}
          </button>
        )}
      </form>
      </div>
    </main>
  )
}
