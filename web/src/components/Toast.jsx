import React, { useEffect } from 'react'

export default function Toast({ toast, onClose }) {
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => onClose?.(), 4500)
    return () => clearTimeout(timer)
  }, [toast, onClose])

  if (!toast) return null

  const tone =
    toast.type === 'error'
      ? 'border-bad/40 bg-surface text-bad'
      : toast.type === 'success'
      ? 'border-ok/40 bg-surface text-ok'
      : toast.type === 'warning'
      ? 'border-warn/40 bg-surface text-warn'
      : 'border-accent/40 bg-surface text-ink'

  return (
    <div className="fixed bottom-5 right-5 z-50 max-w-sm animate-slideLeft">
      <div className={`flex items-start gap-3 px-4 py-3 rounded-lg border shadow-xl ${tone}`}>
        <span className="text-xs font-medium leading-snug flex-1 text-ink">{toast.message}</span>
        <button
          onClick={onClose}
          className="text-ink-dim hover:text-ink text-xs leading-none cursor-pointer"
          aria-label="Fechar aviso"
        >
          ✕
        </button>
      </div>
    </div>
  )
}
