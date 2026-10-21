import { useEffect, useRef, useSyncExternalStore } from 'react'
import { confirmStore } from '../lib/confirm.js'
import Icon from './Icon.jsx'

export default function ConfirmModal() {
  const dialog = useSyncExternalStore(confirmStore.subscribe, () => confirmStore.get())
  const confirmBtnRef = useRef(null)

  useEffect(() => {
    if (dialog) {
      const handleKeyDown = (e) => {
        if (e.key === 'Escape') {
          e.preventDefault()
          dialog.close(false)
        }
      }
      window.addEventListener('keydown', handleKeyDown)
      const timer = setTimeout(() => confirmBtnRef.current?.focus(), 50)
      return () => {
        clearTimeout(timer)
        window.removeEventListener('keydown', handleKeyDown)
      }
    }
  }, [dialog])

  if (!dialog) return null

  return (
    <div
      className="modal-backdrop"
      onClick={() => dialog.close(false)}
      role="presentation"
    >
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-title"
        aria-describedby="modal-desc"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-body">
          <div className={`modal-icon-bubble ${dialog.danger ? 'danger' : ''}`}>
            <Icon name={dialog.danger ? 'logout' : 'database'} size={20} />
          </div>
          <div className="modal-content">
            <h3 id="modal-title">{dialog.title}</h3>
            <p id="modal-desc" className="modal-desc">{dialog.message}</p>
          </div>
        </div>
        <div className="modal-actions">
          <button
            type="button"
            className="secondary"
            onClick={() => dialog.close(false)}
          >
            {dialog.cancelText}
          </button>
          <button
            type="button"
            ref={confirmBtnRef}
            className={dialog.danger ? 'danger' : 'primary'}
            onClick={() => dialog.close(true)}
          >
            {dialog.confirmText}
          </button>
        </div>
      </div>
    </div>
  )
}
