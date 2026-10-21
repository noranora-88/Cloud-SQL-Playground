import React, { useEffect, useRef, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { auth } from '../lib/api.js'
import Icon from './Icon.jsx'

export default function QuietNav() {
  const { pathname } = useLocation()
  const containerRef = useRef(null)
  const navItemsRef = useRef({})
  const [indicator, setIndicator] = useState({ left: 0, width: 0, opacity: 0 })
  const [hovered, setHovered] = useState(null)

  const items = [
    { path: '/', label: 'Editor', icon: 'code', end: true },
    { path: '/how-it-works', label: 'How it works', icon: 'list', end: false },
    { path: '/history', label: 'History', icon: 'history', end: false },
    ...(auth.role === 'admin' ? [{ path: '/admin', label: 'Admin', icon: 'database', end: false }] : []),
  ]

  const activePath = items.find((item) => (item.end ? pathname === item.path : pathname.startsWith(item.path)))?.path || '/'

  const updatePosition = (path) => {
    const el = navItemsRef.current[path]
    const container = containerRef.current
    if (el && container) {
      const containerRect = container.getBoundingClientRect()
      const elRect = el.getBoundingClientRect()
      const left = elRect.left - containerRect.left
      const width = elRect.width
      setIndicator({ left, width, opacity: 1 })
    }
  }

  useEffect(() => {
    const current = hovered || activePath
    updatePosition(current)
  }, [pathname, hovered, activePath, auth.role])

  useEffect(() => {
    // Initial mount and window resize
    const handleResize = () => updatePosition(hovered || activePath)
    window.addEventListener('resize', handleResize)
    const timer = setTimeout(() => updatePosition(activePath), 50)
    return () => {
      window.removeEventListener('resize', handleResize)
      clearTimeout(timer)
    }
  }, [activePath])

  return (
    <nav
      className="quiet-nav"
      ref={containerRef}
      onMouseLeave={() => setHovered(null)}
      aria-label="เมนูหลักแนวนอน"
    >
      {items.map((item) => {
        const isActive = activePath === item.path
        return (
          <NavLink
            key={item.path}
            to={item.path}
            end={item.end}
            ref={(el) => { navItemsRef.current[item.path] = el }}
            className={`quiet-nav-item ${isActive ? 'active' : ''}`}
            onMouseEnter={() => setHovered(item.path)}
          >
            <Icon name={item.icon} size={16} />
            <span>{item.label}</span>
          </NavLink>
        )
      })}
      <span
        className="quiet-traveling-line"
        style={{
          transform: `translateX(${indicator.left}px)`,
          width: `${indicator.width}px`,
          opacity: indicator.opacity,
        }}
        aria-hidden="true"
      />
    </nav>
  )
}
