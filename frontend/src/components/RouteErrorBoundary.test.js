import { expect, test, vi } from 'vitest'
import RouteErrorBoundary from './RouteErrorBoundary.jsx'

test('children render until a page fails, then a Thai reload prompt replaces them', () => {
  const boundary = new RouteErrorBoundary({ children: 'page' })
  expect(boundary.render()).toBe('page')

  expect(RouteErrorBoundary.getDerivedStateFromError(new Error('Failed to fetch dynamically imported module')))
    .toEqual({ failed: true })
  boundary.state = { failed: true }
  const view = boundary.render()
  const [message, button] = view.props.children
  expect(view.props.role).toBe('alert')
  expect(message.props.children).toContain('โหลดหน้านี้ไม่สำเร็จ')
  expect(button.props.children).toBe('โหลดหน้าใหม่')

  const reload = vi.fn()
  vi.stubGlobal('window', { location: { reload } })
  button.props.onClick()
  expect(reload).toHaveBeenCalledOnce()
  vi.unstubAllGlobals()
})
