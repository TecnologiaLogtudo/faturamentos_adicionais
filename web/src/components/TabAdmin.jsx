import React, { useEffect, useMemo, useState } from 'react'
import { api } from '../services/api'
import { templateConfig } from '../template.config'

export default function TabAdmin({ jobs = [], runtimeConfig, onConfigUpdated, showToast }) {
  const [subTab, setSubTab] = useState('visao')

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1 border-b border-edge pb-px">
        {[
          { id: 'visao', label: 'Visão Geral' },
          { id: 'trace', label: 'Trace & Audit' },
          { id: 'logs', label: 'Sessões & Reset' },
          { id: 'config', label: 'Configurações & Delays' },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setSubTab(t.id)}
            className={`px-4 py-2 text-xs font-semibold rounded-t-md border-b-2 transition-colors cursor-pointer ${
              subTab === t.id
                ? 'text-accent border-accent'
                : 'text-ink-muted border-transparent hover:text-ink'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {subTab === 'visao' && <VisaoGeral jobs={jobs} />}
      {subTab === 'trace' && <TraceAudit jobs={jobs} />}
      {subTab === 'logs' && <SessoesReset showToast={showToast} />}
      {subTab === 'config' && (
        <ConfigDelays
          runtimeConfig={runtimeConfig}
          onConfigUpdated={onConfigUpdated}
          showToast={showToast}
        />
      )}
    </div>
  )
}

function VisaoGeral({ jobs }) {
  const stats = useMemo(() => {
    const completed = jobs.filter((j) => j.status === 'COMPLETED').length
    const failed = jobs.filter((j) => j.status === 'FAILED').length
    const cancelled = jobs.filter((j) => j.status === 'CANCELLED').length
    const totalItems = jobs.reduce((s, j) => s + (j.total_items || 0), 0)
    const totalOk = jobs.reduce((s, j) => s + (j.success_count || 0), 0)
    const totalErr = jobs.reduce((s, j) => s + (j.error_count || 0), 0)
    const rate = totalItems ? ((totalOk / totalItems) * 100).toFixed(1) : '—'
    const durations = jobs.filter((j) => j.duration_seconds > 0 && j.total_items > 0)
    const avgPerItem = durations.length
      ? durations.reduce((s, j) => s + j.duration_seconds / j.total_items, 0) / durations.length
      : null
    return { completed, failed, cancelled, totalItems, totalOk, totalErr, rate, avgPerItem }
  }, [jobs])

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Kpi
          label="Lotes concluídos"
          value={stats.completed}
          tone="ok"
          sub={`${stats.failed} falhas · ${stats.cancelled} cancel.`}
        />
        <Kpi
          label="Taxa de sucesso"
          value={`${stats.rate}${stats.rate !== '—' ? '%' : ''}`}
          tone={Number(stats.rate) >= 90 ? 'ok' : Number(stats.rate) >= 70 ? 'warn' : 'bad'}
          sub={`${stats.totalOk}/${stats.totalItems} itens`}
        />
        <Kpi
          label="Itens com erro"
          value={stats.totalErr}
          tone={stats.totalErr > 0 ? 'bad' : 'ok'}
          sub="acumulado"
        />
        <Kpi
          label="Tempo médio / item"
          value={stats.avgPerItem != null ? `${stats.avgPerItem.toFixed(1)}s` : '—'}
          tone="neutral"
          sub="média global"
        />
      </div>

      <div className="card-panel overflow-hidden">
        <div className="px-4 py-3 border-b border-edge">
          <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
            Últimos lotes registrados
          </h3>
        </div>
        <div className="overflow-y-auto" style={{ maxHeight: 340 }}>
          <table className="custom-table">
            <thead>
              <tr>
                <th>Lote</th>
                <th>Status</th>
                <th>UF</th>
                <th>OK / Falha</th>
                <th>Duração</th>
                <th>Operador</th>
              </tr>
            </thead>
            <tbody>
              {jobs.slice(0, 20).map((j) => (
                <tr key={j.id}>
                  <td className="font-mono text-xs text-accent">{j.id}</td>
                  <td className="font-mono text-xs">{j.status}</td>
                  <td className="text-xs">{j.uf || '—'}</td>
                  <td className="font-mono text-xs">
                    <span className="text-ok">{j.success_count ?? 0}</span> /{' '}
                    <span className="text-bad">{j.error_count ?? 0}</span>
                  </td>
                  <td className="font-mono text-xs text-ink-muted">
                    {j.duration_seconds != null ? `${j.duration_seconds.toFixed(1)}s` : '—'}
                  </td>
                  <td className="font-mono text-xs text-ink-muted">{j.username || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function TraceAudit({ jobs }) {
  const [selectedId, setSelectedId] = useState(jobs[0]?.id || '')
  const [errors, setErrors] = useState([])
  const [browserLogs, setBrowserLogs] = useState([])

  useEffect(() => {
    if (!selectedId) return
    let active = true
    Promise.all([
      api.getAdminJobErrors(selectedId).catch(() => ({ errors: [] })),
      api.getAdminBrowserLogs(selectedId).catch(() => ({ logs: [] })),
    ]).then(([errRes, logRes]) => {
      if (!active) return
      setErrors(errRes.errors || [])
      setBrowserLogs(logRes.logs || [])
    })
    return () => {
      active = false
    }
  }, [selectedId])

  return (
    <div className="space-y-4">
      <div className="card-panel p-4 flex flex-wrap items-center gap-3">
        <span className="text-xs font-semibold text-ink-muted">Selecionar lote para auditoria:</span>
        <select
          value={selectedId}
          onChange={(e) => setSelectedId(e.target.value)}
          className="input-field w-72 font-mono text-xs"
        >
          {jobs.map((j) => (
            <option key={j.id} value={j.id}>
              {j.id} · {j.filename || 'planilha'} ({j.status})
            </option>
          ))}
        </select>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="card-panel p-4 space-y-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
            Erros Técnicos ({errors.length})
          </h4>
          <div className="max-h-72 overflow-y-auto space-y-2">
            {errors.length === 0 ? (
              <p className="text-xs text-ink-dim italic">Nenhum erro técnico neste lote.</p>
            ) : (
              errors.map((e) => (
                <div key={e.id} className="p-2.5 rounded bg-raised border border-edge text-xs">
                  <p className="font-mono text-bad">{e.message}</p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="card-panel p-4 space-y-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
            Logs do Navegador ({browserLogs.length})
          </h4>
          <div className="max-h-72 overflow-y-auto space-y-1.5">
            {browserLogs.length === 0 ? (
              <p className="text-xs text-ink-dim italic">Sem logs de navegador capturados.</p>
            ) : (
              browserLogs.slice(0, 80).map((b) => (
                <div key={b.id} className="font-mono text-[11px] text-ink-muted border-b border-edge pb-1">
                  <span className="text-accent">[{b.level}]</span> {b.message}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function SessoesReset({ showToast }) {
  const [password, setPassword] = useState('')
  const [resetting, setResetting] = useState(false)

  const handleReset = async () => {
    if (!password) {
      showToast?.('Informe a senha administrativa para confirmar o reset.', 'warning')
      return
    }
    setResetting(true)
    try {
      await api.resetLogs(password)
      setPassword('')
      showToast?.('Histórico e artefatos removidos com sucesso.', 'success')
    } catch (err) {
      showToast?.(err.message || 'Falha ao resetar logs.', 'error')
    } finally {
      setResetting(false)
    }
  }

  return (
    <div className="card-panel p-5 max-w-lg space-y-3 border-bad/30">
      <h3 className="text-xs font-bold uppercase tracking-wider text-bad">
        Limpar Histórico e Artefatos (Ação Destrutiva)
      </h3>
      <p className="text-xs text-ink-muted leading-relaxed">
        Remove todos os registros de lotes, itens, logs de navegador e artefatos salvos no servidor.
        Exige a senha administrativa configurada no ambiente.
      </p>
      <input
        type="password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        placeholder="Senha administrativa"
        className="input-field font-mono"
      />
      <button onClick={handleReset} disabled={resetting} className="btn btn-danger">
        {resetting ? 'Limpando…' : 'Confirmar Reset Total'}
      </button>
    </div>
  )
}

function ConfigDelays({ runtimeConfig, onConfigUpdated, showToast }) {
  const [form, setForm] = useState({
    default_uf: runtimeConfig?.default_uf || 'Bahia',
    step_delay: runtimeConfig?.step_delay ?? 1500,
    page_timeout: runtimeConfig?.page_timeout ?? 30000,
    network_delay: runtimeConfig?.network_delay ?? 3000,
    interaction_delay: runtimeConfig?.interaction_delay ?? 500,
    typing_delay: runtimeConfig?.typing_delay ?? 75,
    admin_password: '',
  })
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!runtimeConfig) return
    setForm((prev) => ({
      ...prev,
      default_uf: runtimeConfig.default_uf || prev.default_uf,
      step_delay: runtimeConfig.step_delay ?? prev.step_delay,
      page_timeout: runtimeConfig.page_timeout ?? prev.page_timeout,
      network_delay: runtimeConfig.network_delay ?? prev.network_delay,
      interaction_delay: runtimeConfig.interaction_delay ?? prev.interaction_delay,
      typing_delay: runtimeConfig.typing_delay ?? prev.typing_delay,
    }))
  }, [runtimeConfig])

  const handleSave = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      const updated = await api.saveConfig({
        ...form,
        step_delay: Number(form.step_delay),
        page_timeout: Number(form.page_timeout),
        network_delay: Number(form.network_delay),
        interaction_delay: Number(form.interaction_delay),
        typing_delay: Number(form.typing_delay),
      })
      onConfigUpdated?.(updated)
      setForm((prev) => ({ ...prev, admin_password: '' }))
      showToast?.('Parâmetros operacionais salvos com sucesso.', 'success')
    } catch (err) {
      showToast?.(err.message || 'Erro ao salvar configurações.', 'error')
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={handleSave} className="card-panel p-5 max-w-2xl space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
            Parâmetros Técnicos do Robô (Playwright)
          </h3>
          <p className="text-[11px] text-ink-dim mt-0.5">
            Concorrência máxima configurada no servidor:{' '}
            <b className="text-ink font-mono">{runtimeConfig?.max_concurrent_jobs ?? 4}</b> lotes simultâneos
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label className="block text-[11px] font-semibold text-ink-muted mb-1">UF Padrão</label>
          <select
            value={form.default_uf}
            onChange={(e) => setForm({ ...form, default_uf: e.target.value })}
            className="input-field"
          >
            {templateConfig.ufs.map((uf) => (
              <option key={uf} value={uf}>
                {uf}
              </option>
            ))}
          </select>
        </div>
        <NumField label="Timeout Página (ms)" value={form.page_timeout} onChange={(v) => setForm({ ...form, page_timeout: v })} />
        <NumField label="Pausa entre NFs (ms)" value={form.step_delay} onChange={(v) => setForm({ ...form, step_delay: v })} />
        <NumField label="Espera Rede (ms)" value={form.network_delay} onChange={(v) => setForm({ ...form, network_delay: v })} />
        <NumField label="Interação (ms)" value={form.interaction_delay} onChange={(v) => setForm({ ...form, interaction_delay: v })} />
        <NumField label="Digitação (ms)" value={form.typing_delay} onChange={(v) => setForm({ ...form, typing_delay: v })} />
      </div>

      <div className="pt-2 border-t border-edge flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[200px]">
          <label className="block text-[11px] font-semibold text-ink-muted mb-1">
            Senha Administrativa (necessária para salvar)
          </label>
          <input
            type="password"
            value={form.admin_password}
            onChange={(e) => setForm({ ...form, admin_password: e.target.value })}
            placeholder="Senha admin do ambiente"
            className="input-field font-mono"
          />
        </div>
        <button type="submit" disabled={saving} className="btn btn-primary">
          {saving ? 'Salvando…' : 'Salvar Parâmetros'}
        </button>
      </div>
    </form>
  )
}

function NumField({ label, value, onChange }) {
  return (
    <div>
      <label className="block text-[11px] font-semibold text-ink-muted mb-1">{label}</label>
      <input
        type="number"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="input-field font-mono"
      />
    </div>
  )
}

function Kpi({ label, value, tone = 'neutral', sub }) {
  const color =
    tone === 'ok'
      ? 'text-ok'
      : tone === 'warn'
      ? 'text-warn'
      : tone === 'bad'
      ? 'text-bad'
      : 'text-ink'
  return (
    <div className="card-panel p-4">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">{label}</p>
      <p className={`text-2xl font-bold font-mono mt-1 ${color}`}>{value}</p>
      {sub && <p className="text-[11px] text-ink-dim mt-1">{sub}</p>}
    </div>
  )
}
