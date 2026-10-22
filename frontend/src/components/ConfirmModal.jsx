import { useEffect, useRef, useSyncExternalStore } from 'react'
import { confirmStore } from '../lib/confirm.js'
import Icon from './Icon.jsx'

export default function ConfirmModal() {
  const dialog = useSyncExternalStore(confirmStore.subscribe, () => confirmStore.get())
  const modalCardRef = useRef(null)
  const confirmBtnRef = useRef(null)

  useEffect(() => {
    if (dialog) {
      const handleKeyDown = (e) => {
        if (e.key === 'Escape') {
          e.preventDefault()
          dialog.close(false)
          return
        }
        if (e.key === 'Tab' && modalCardRef.current) {
          const focusables = modalCardRef.current.querySelectorAll(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
          if (!focusables.length) return
          const first = focusables[0]
          const last = focusables[focusables.length - 1]

          if (e.shiftKey) {
            if (document.activeElement === first || !modalCardRef.current.contains(document.activeElement)) {
              e.preventDefault()
              last.focus()
            }
          } else {
            if (document.activeElement === last || !modalCardRef.current.contains(document.activeElement)) {
              e.preventDefault()
              first.focus()
            }
          }
        }
      }

      window.addEventListener('keydown', handleKeyDown)
      const timer = setTimeout(() => confirmBtnRef.current?.focus(), 20)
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
        ref={modalCardRef}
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
