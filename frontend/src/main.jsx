import React, { lazy, Suspense, useEffect, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { auth } from './lib/api.js'
import Login from './pages/Login.jsx'
import History from './pages/History.jsx'
import Shared from './pages/Shared.jsx'
import ModeBanner from './components/ModeBanner.jsx'
import Icon from './components/Icon.jsx'
import AuthSession from './components/AuthSession.jsx'
import './styles.css'

const Editor = lazy(() => import('./pages/Editor.jsx'))
const Admin = lazy(() => import('./pages/Admin.jsx'))

function RouteTitle() {
  const { pathname } = useLocation()
  useEffect(() => {
    const title = pathname === '/login' ? 'เข้าสู่ระบบ' : pathname === '/history' ? 'ประวัติ SQL'
      : pathname.startsWith('/share/') ? 'SQL ที่แชร์' : 'พื้นที่ฝึก SQL'
    document.title = `${title} | Cloud SQL Playground`
  }, [pathname])
  return null
}

function Protected({ children }) {
  const token = useSyncExternalStore(auth.subscribe, () => auth.token)
  return token ? children : <Navigate to="/login" replace />
}

export function Layout({ children }) {
  const navigate = useNavigate()
  const logout = () => {
    auth.clear()
    navigate('/login')
  }
  return (
    <div className="app">
      <a className="skip-link" href="#main-content">ข้ามไปเนื้อหาหลัก</a>
      <aside className="app-rail" aria-label="เมนูหลัก">
        <div className="brand"><span className="brand-mark"><Icon name="database" size={25} /></span><strong>Cloud SQL<span>Playground</span></strong></div>
        <nav aria-label="หน้าทำงาน">
          <NavLink to="/" end><Icon name="code" />Editor</NavLink>
          <NavLink to="/history"><Icon name="history" />History</NavLink>
          {auth.role === 'admin' && <NavLink to="/admin"><Icon name="database" />Admin</NavLink>}
        </nav>
        <div className="rail-bottom"><p>ฝึก SQL ในพื้นที่ของคุณ</p><button className="logout" onClick={logout}><Icon name="logout" />ออกจากระบบ</button></div>
      </aside>
      <div className="app-content"><header><div className="topbar"><span>Cloud SQL Playground</span><span className="account-label">{auth.userId ? `user_${auth.userId}` : 'Workspace'}</span></div><ModeBanner /><AuthSession /></header>{children}</div>
    </div>
  )
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <RouteTitle />
      <Suspense fallback={<p className="page" role="status">กำลังโหลด Editor…</p>}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/share/:id" element={<Shared />} />
        <Route path="/" element={<Protected><Layout><Editor /></Layout></Protected>} />
        <Route path="/history" element={<Protected><Layout><History /></Layout></Protected>} />
        <Route path="/admin" element={<Protected><Layout><Admin /></Layout></Protected>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
    </BrowserRouter>
  </React.StrictMode>,
)
