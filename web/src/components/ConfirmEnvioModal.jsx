import React from 'react'

export default function ConfirmEnvioModal({ open, totalValid, filename, uf, onCancel, onConfirm }) {
  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4 animate-fadeIn"
      onClick={onCancel}
    >
      <div
        className="card-panel max-w-md w-full p-6 space-y-4 border-warn/40"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-lg bg-warn/15 text-warn flex items-center justify-center shrink-0 font-bold">
            !
          </div>
          <div>
            <h3 className="text-sm font-bold text-ink">Confirmar Execução em Modo Produção</h3>
            <p className="text-xs text-ink-muted mt-1 leading-relaxed">
              Você selecionou <b className="text-warn">Modo Produção (Executar Envios)</b>. O robô irá
              lançar e enviar os CT-es diretamente no BSoft.
            </p>
          </div>
        </div>

        <div className="rounded-lg bg-raised border border-edge p-3 space-y-1.5 text-xs">
          <div className="flex justify-between">
            <span className="text-ink-muted">Planilha:</span>
            <span className="font-mono text-ink truncate max-w-[230px]">{filename || '—'}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-ink-muted">UF selecionada:</span>
            <span className="font-semibold text-ink">{uf || 'Bahia'}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-ink-muted">Notas prontas para envio:</span>
            <span className="font-mono font-bold text-accent">{totalValid}</span>
          </div>
        </div>

        <p className="text-[11px] text-ink-dim">
          Se quiser apenas validar sem enviar no sistema, cancele e selecione <b>Modo Teste (Seguro)</b>.
        </p>

        <div className="flex items-center justify-end gap-2 pt-2">
          <button onClick={onCancel} className="btn btn-secondary">
            Voltar
          </button>
          <button onClick={onConfirm} className="btn btn-primary">
            Confirmar e Iniciar Envios
          </button>
        </div>
      </div>
    </div>
  )
}
