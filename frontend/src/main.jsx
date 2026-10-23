import React, { lazy, Suspense, useEffect, useSyncExternalStore } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { auth } from './lib/api.js'
import Login from './pages/Login.jsx'
import History from './pages/History.jsx'
import Shared from './pages/Shared.jsx'
import HowItWorks from './pages/HowItWorks.jsx'
import ModeBanner from './components/ModeBanner.jsx'
import Icon from './components/Icon.jsx'
import AuthSession from './components/AuthSession.jsx'
import QuietNav from './components/QuietNav.jsx'
import ConfirmModal from './components/ConfirmModal.jsx'
import RouteErrorBoundary from './components/RouteErrorBoundary.jsx'
import './styles.css'

const Editor = lazy(() => import('./pages/Editor.jsx'))
const Admin = lazy(() => import('./pages/Admin.jsx'))

function RouteTitle() {
  const { pathname } = useLocation()
  useEffect(() => {
    const title = pathname === '/login' ? 'เข้าสู่ระบบ' : pathname === '/history' ? 'ประวัติ SQL'
      : pathname === '/how-it-works' ? 'How it works'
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
      <div className="app-content">
        <header>
          <div className="topbar">
            <div className="topbar-left">
              <span className="brand-mark">
                <Icon name="database" size={18} />
              </span>
              <div className="brand-text">
                <strong>Cloud SQL</strong>
                <span>Playground</span>
              </div>
            </div>

            <QuietNav />

            <div className="topbar-right">
              <span className="account-label">{auth.userId ? `stu_${auth.userId}` : 'Workspace'}</span>
              <button className="topbar-logout logout" onClick={logout} title="ออกจากระบบ">
                <Icon name="logout" size={14} />
                <span>ออกจากระบบ</span>
              </button>
            </div>
          </div>
          <ModeBanner />
          <AuthSession />
        </header>
        {children}
      </div>
    </div>
  )
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <RouteTitle />
      <RouteErrorBoundary>
      <Suspense fallback={<p className="page" role="status">กำลังโหลด Editor…</p>}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/share/:id" element={<Shared />} />
        <Route path="/how-it-works" element={<Protected><Layout><HowItWorks /></Layout></Protected>} />
        <Route path="/" element={<Protected><Layout><Editor /></Layout></Protected>} />
        <Route path="/history" element={<Protected><Layout><History /></Layout></Protected>} />
        <Route path="/admin" element={<Protected><Layout><Admin /></Layout></Protected>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
      </RouteErrorBoundary>
      <ConfirmModal />
    </BrowserRouter>
  </React.StrictMode>,
)
