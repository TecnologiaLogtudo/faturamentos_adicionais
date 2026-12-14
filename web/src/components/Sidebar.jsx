import React from 'react'
import { useTheme } from '../context/ThemeContext'
import { withBasePath } from '../services/api'
import { templateConfig } from '../template.config'

export default function Sidebar({
  activeTab,
  setActiveTab,
  isConnected,
  currentJob,
  isProcessing,
  isPaused,
  progress,
  activeItem,
  onGoToJob,
}) {
  const { theme, toggleTheme } = useTheme()

  const jobStatus = currentJob?.status || null
  const isRunning = jobStatus === 'RUNNING'
  const isPausedSt = jobStatus === 'PAUSED'
  const pct = Math.round((progress || 0) * 100)
  const done = currentJob?.success_count || 0
  const total = currentJob?.total_items || 0
  const hasActivity = isProcessing || isRunning || isPausedSt

  return (
    <aside className="w-64 shrink-0 border-r border-edge bg-surface flex flex-col h-screen sticky top-0">
      <div className="flex items-center gap-3 px-4 h-16 border-b border-edge">
        <img
          src={withBasePath(templateConfig.brand.logoPath)}
          alt={templateConfig.brand.name}
          className="h-8 w-auto object-contain"
          onError={(e) => {
            e.currentTarget.style.display = 'none'
          }}
        />
        <div className="flex flex-col leading-tight">
          <span className="font-semibold text-sm text-ink">
            {templateConfig.brand.name}{' '}
            <span className="text-accent">{templateConfig.brand.highlight}</span>
          </span>
          <span className="text-[10px] font-mono text-ink-dim tracking-wider">
            {templateConfig.brand.subtitle}
          </span>
        </div>
      </div>

      <nav className="px-3 py-4 space-y-1">
        {templateConfig.navItems.map((item) => (
          <button
            key={item.id}
            onClick={() => setActiveTab(item.id)}
            className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
          >
            <span>{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="px-3 mt-2">
        <div
          onClick={onGoToJob}
          className={`rounded-lg border p-3 cursor-pointer transition-colors ${
            hasActivity
              ? 'border-accent/40 bg-accent-soft'
              : 'border-edge bg-raised hover:border-edge-strong'
          }`}
        >
          <div className="flex items-center justify-between mb-2">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Lote Ativo
            </span>
            {hasActivity && (
              <span className={`w-2 h-2 rounded-full pulse-dot ${isPausedSt ? 'bg-warn' : 'bg-ok'}`} />
            )}
          </div>

          {currentJob ? (
            <>
              <p className="font-mono text-xs font-semibold text-ink truncate" title={currentJob.id}>
                {currentJob.id}
              </p>

              <div className="flex items-baseline justify-between mt-1.5">
                <span className="font-mono text-[11px] text-ink-muted">
                  {done}/{total}
                </span>
                <span className="font-mono text-[11px] font-bold text-accent">{pct}%</span>
              </div>
              <div className="progress-track mt-1" style={{ height: 4 }}>
                <div className="progress-fill" style={{ width: `${pct}%` }} />
              </div>

              <div className="mt-2 pt-2 border-t border-edge">
                <span className="text-[10px] text-ink-dim uppercase tracking-wider">Processando</span>
                <p className="font-mono text-[11px] text-ink truncate mt-0.5">
                  {activeItem?.nota_fiscal || '—'}
                </p>
              </div>

              <div className="mt-2">
                <span
                  className={`pill ${
                    isRunning ? 'pill-success' : isPausedSt ? 'pill-warning' : 'pill-muted'
                  }`}
                >
                  {isRunning ? 'Executando' : isPausedSt ? 'Pausado' : statusLabel(jobStatus)}
                </span>
              </div>
            </>
          ) : (
            <p className="text-[11px] text-ink-dim italic">Nenhum lote em andamento</p>
          )}
        </div>
      </div>

      <div className="mt-auto px-3 pb-4 space-y-2">
        <div className="flex items-center gap-2 px-2 py-1.5 rounded-lg bg-raised border border-edge">
          <span
            className={`w-2 h-2 rounded-full shrink-0 ${
              isConnected ? 'bg-ok' : 'bg-warn pulse-dot'
            }`}
          />
          <span className="text-[11px] text-ink-muted truncate">
            {isConnected ? 'Sistema pronto' : 'Reconectando…'}
          </span>
        </div>

        <a
          href={withBasePath('/manual-usuario')}
          target="_blank"
          rel="noreferrer"
          className="nav-item justify-center border border-edge text-xs"
        >
          Manual do Usuário
        </a>

        <button
          onClick={toggleTheme}
          className="nav-item justify-center border border-edge"
          title={theme === 'dark' ? 'Tema claro' : 'Tema escuro'}
        >
          {theme === 'dark' ? '☾ Tema escuro' : '☀ Tema claro'}
        </button>
      </div>
    </aside>
  )
}

function statusLabel(st) {
  const map = {
    PENDING: 'Pronto',
    RUNNING: 'Executando',
    PAUSED: 'Pausado',
    COMPLETED: 'Concluído',
    FAILED: 'Falhou',
    CANCELLED: 'Cancelado',
  }
  return map[st] || st || '—'
}
