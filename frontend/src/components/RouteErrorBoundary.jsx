import React from 'react'

// Catches a page that fails to render, including a lazy chunk that could not be downloaded
// (offline, or the files changed after a deploy). Reloading fetches the current files.
export default class RouteErrorBoundary extends React.Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="page" role="alert">
        <p className="message error">โหลดหน้านี้ไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วกดโหลดใหม่อีกครั้ง</p>
        <button type="button" onClick={() => window.location.reload()}>โหลดหน้าใหม่</button>
      </div>
    )
  }
}
