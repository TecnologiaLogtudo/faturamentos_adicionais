import React, { useEffect, useMemo, useRef, useState } from 'react'

export default function TerminalLogs({ logs = [], isLive = false, onClear }) {
  const [filterLevel, setFilterLevel] = useState('ALL')
  const [search, setSearch] = useState('')
  const [autoScroll, setAutoScroll] = useState(true)
  const bodyRef = useRef(null)

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return logs.filter((l) => {
      const lvl = (l.level || 'INFO').toUpperCase()
      const matchLvl = filterLevel === 'ALL' || lvl === filterLevel
      const matchText = !q || (l.message || '').toLowerCase().includes(q)
      return matchLvl && matchText
    })
  }, [logs, filterLevel, search])

  useEffect(() => {
    if (autoScroll && bodyRef.current) {
      bodyRef.current.scrollTop = bodyRef.current.scrollHeight
    }
  }, [filtered, autoScroll])

  return (
    <div className="card-panel flex flex-col overflow-hidden" style={{ height: 520 }}>
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-edge">
        <div className="flex items-center gap-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
            Console de Execução
          </h3>
          {isLive && (
            <span className="pill pill-success">
              <span className="w-1.5 h-1.5 rounded-full bg-ok pulse-dot" />
              AO VIVO
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filtrar logs…"
            className="input-field text-[11px] py-1 px-2 w-32"
          />
          <select
            value={filterLevel}
            onChange={(e) => setFilterLevel(e.target.value)}
            className="input-field text-[11px] py-1 px-2 w-24 font-mono"
          >
            <option value="ALL">Todos</option>
            <option value="INFO">INFO</option>
            <option value="SUCCESS">OK</option>
            <option value="WARNING">AVISO</option>
            <option value="ERROR">ERRO</option>
          </select>
          <label className="flex items-center gap-1 text-[11px] text-ink-muted cursor-pointer select-none">
            <input
              type="checkbox"
              checked={autoScroll}
              onChange={(e) => setAutoScroll(e.target.checked)}
              className="accent-[var(--color-accent)]"
            />
            Auto
          </label>
          {onClear && (
            <button onClick={onClear} className="btn btn-secondary text-[11px] py-1 px-2">
              Limpar
            </button>
          )}
        </div>
      </div>

      <div ref={bodyRef} className="terminal flex-1 overflow-y-auto p-3 space-y-1 text-[11.5px] leading-relaxed border-0 rounded-none">
        {filtered.length === 0 ? (
          <div className="h-full flex items-center justify-center text-ink-dim italic text-xs">
            Aguardando registros de execução…
          </div>
        ) : (
          filtered.map((entry, idx) => {
            const lvl = (entry.level || 'INFO').toUpperCase()
            const color =
              lvl === 'ERROR'
                ? 'text-bad'
                : lvl === 'WARNING'
                ? 'text-warn'
                : lvl === 'SUCCESS'
                ? 'text-ok'
                : 'text-[#8b949e]'

            return (
              <div key={idx} className="flex items-start gap-2 break-words">
                <span className="text-ink-dim shrink-0 select-none">[{entry.timestamp || '--:--'}]</span>
                {entry.phase && (
                  <span className="text-accent shrink-0 font-semibold">{entry.phase}</span>
                )}
                <span className={`shrink-0 font-bold w-14 ${color}`}>{lvl}</span>
                <span className="text-[#d5dde5] flex-1">{entry.message}</span>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
