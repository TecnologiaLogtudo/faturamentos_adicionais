import React from 'react'

export default function ScreenshotModal({ url, onClose }) {
  if (!url) return null

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4 animate-fadeIn"
      onClick={onClose}
    >
      <div
        className="card-panel max-w-5xl w-full max-h-[90vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-edge">
          <span className="text-xs font-semibold text-ink">Evidência de Tela (Screenshot)</span>
          <div className="flex items-center gap-2">
            <a href={url} target="_blank" rel="noreferrer" className="btn btn-secondary text-xs">
              Abrir em nova aba
            </a>
            <button onClick={onClose} className="btn btn-secondary text-xs">
              Fechar
            </button>
          </div>
        </div>
        <div className="p-4 overflow-auto bg-app flex items-center justify-center">
          <img src={url} alt="Screenshot do erro" className="max-w-full max-h-[75vh] rounded border border-edge" />
        </div>
      </div>
    </div>
  )
}
