import React, { useMemo, useState } from 'react'
import { api, session } from '../services/api'
import { formatUserFriendlyError } from '../utils/formatError'

export default function TabHistorico({
  jobs = [],
  knownErrors = {},
  onSelectJob,
  onOpenScreenshot,
}) {
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('TODOS')
  const [scopeFilter, setScopeFilter] = useState('TODOS')
  const [detail, setDetail] = useState(null)
  const [loadingDetail, setLoadingDetail] = useState(false)

  const filtered = useMemo(() => {
    const mySession = session.getBrowserId()
    const q = search.trim().toLowerCase()
    return jobs.filter((j) => {
      const matchSearch =
        !q ||
        (j.filename || '').toLowerCase().includes(q) ||
        (j.id || '').toLowerCase().includes(q) ||
        (j.username || '').toLowerCase().includes(q) ||
        (j.uf || '').toLowerCase().includes(q)
      const matchStatus = statusFilter === 'TODOS' || j.status === statusFilter
      const matchScope = scopeFilter === 'TODOS' || (j.session_token && j.session_token === mySession)
      return matchSearch && matchStatus && matchScope
    })
  }, [jobs, search, statusFilter, scopeFilter])

  const openDetail = async (jobId) => {
    setLoadingDetail(true)
    try {
      const res = await api.getJob(jobId)
      setDetail(res)
    } catch {
      setDetail(null)
    } finally {
      setLoadingDetail(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-bold text-ink">
          Histórico de Lotes
          <span className="text-ink-dim font-normal font-mono text-xs ml-2">
            {filtered.length} de {jobs.length}
          </span>
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            placeholder="Buscar por arquivo, lote, operador…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="input-field w-64"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="input-field w-36 font-mono text-xs"
          >
            <option value="TODOS">TODOS</option>
            <option value="COMPLETED">Concluídos</option>
            <option value="FAILED">Falhos</option>
            <option value="CANCELLED">Cancelados</option>
            <option value="RUNNING">Executando</option>
            <option value="PENDING">Prontos</option>
          </select>
          <select
            value={scopeFilter}
            onChange={(e) => setScopeFilter(e.target.value)}
            className="input-field w-44 font-mono text-xs"
          >
            <option value="TODOS">Todos os Operadores</option>
            <option value="MEUS">Apenas Meus Lotes</option>
          </select>
        </div>
      </div>

      <div className="card-panel overflow-hidden">
        <div className="overflow-y-auto" style={{ maxHeight: 'calc(100vh - 210px)' }}>
          <table className="custom-table">
            <thead>
              <tr>
                <th>Lote</th>
                <th>Arquivo / UF</th>
                <th>Status</th>
                <th>Modo</th>
                <th>Itens (OK / Erro)</th>
                <th>Duração</th>
                <th>Criado em</th>
                <th className="text-right">Ações</th>
              </tr>
            </thead>
            <tbody>
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan="8" className="text-center py-10 text-ink-dim italic text-xs">
                    Nenhum lote encontrado.
                  </td>
                </tr>
              ) : (
                filtered.map((j) => (
                  <tr key={j.id}>
                    <td className="font-mono text-xs text-accent">{j.id}</td>
                    <td>
                      <div className="text-xs font-medium text-ink truncate max-w-[220px]" title={j.filename}>
                        {j.filename || 'planilha.xlsx'}
                      </div>
                      <div className="text-[10px] text-ink-dim">
                        {j.uf || '—'} {j.username ? `· ${j.username}` : ''}
                      </div>
                    </td>
                    <td>
                      <span className={`pill ${jobPill(j.status)}`}>{jobStatusLabel(j.status)}</span>
                    </td>
                    <td>
                      <span className={`pill ${j.executar_envios ? 'pill-warning' : 'pill-muted'}`}>
                        {j.executar_envios ? 'Produção' : 'Teste'}
                      </span>
                    </td>
                    <td className="font-mono text-xs">
                      <span className="text-ok">{j.success_count ?? 0}</span>
                      <span className="text-ink-dim"> / </span>
                      <span className="text-bad">{j.error_count ?? 0}</span>
                      <span className="text-ink-dim"> ({j.total_items ?? 0})</span>
                    </td>
                    <td className="font-mono text-xs text-ink-muted">
                      {j.duration_seconds != null ? `${j.duration_seconds.toFixed(1)}s` : '—'}
                    </td>
                    <td className="font-mono text-[11px] text-ink-muted">
                      {formatDateTime(j.created_at)}
                    </td>
                    <td className="text-right space-x-2">
                      <button
                        onClick={() => openDetail(j.id)}
                        className="btn btn-secondary text-[11px] py-1 px-2.5"
                      >
                        Detalhes
                      </button>
                      {onSelectJob && (
                        <button
                          onClick={() => onSelectJob(j.id)}
                          className="btn btn-primary text-[11px] py-1 px-2.5"
                        >
                          Abrir
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Drawer de Detalhes do Lote */}
      {(detail || loadingDetail) && (
        <div
          className="fixed inset-0 z-50 bg-black/60 flex justify-end animate-fadeIn"
          onClick={() => setDetail(null)}
        >
          <div
            className="w-full max-w-2xl bg-surface border-l border-edge h-full overflow-y-auto p-5 space-y-5 animate-slideLeft"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between pb-3 border-b border-edge">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-ink-dim">
                  Rastreio do Lote
                </span>
                <h3 className="text-base font-bold text-ink font-mono">
                  {detail?.job?.id || 'Carregando…'}
                </h3>
              </div>
              <button onClick={() => setDetail(null)} className="btn btn-secondary text-xs">
                Fechar
              </button>
            </div>

            {loadingDetail ? (
              <p className="text-xs text-ink-muted">Carregando detalhes…</p>
            ) : (
              <>
                {detail.artifacts?.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
                      Arquivos e Evidências
                    </h4>
                    <div className="flex flex-wrap gap-2">
                      {detail.artifacts.map((art) => (
                        <a
                          key={art.id}
                          href={api.downloadArtifactUrl(detail.job.id, art.id)}
                          className={`btn text-xs ${
                            art.type === 'planilha_preenchida' ? 'btn-success' : 'btn-secondary'
                          }`}
                        >
                          {art.type === 'planilha_preenchida'
                            ? `Baixar Planilha Atualizada (${art.filename})`
                            : `${art.type}: ${art.filename}`}
                        </a>
                      ))}
                    </div>
                  </div>
                )}

                <div className="space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
                    Itens ({detail.items?.length || 0})
                  </h4>
                  <div className="border border-edge rounded-lg overflow-hidden">
                    <table className="custom-table">
                      <thead>
                        <tr>
                          <th>Linha</th>
                          <th>NF</th>
                          <th>CT-e</th>
                          <th>Status</th>
                          <th>Observação</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(detail.items || []).map((it) => {
                          const isErr = it.status === 'Erro' || it.status === 'Falha na Validação'
                          const friendly = isErr
                            ? formatUserFriendlyError(it.raw_error || it.message, knownErrors)
                            : null
                          return (
                            <tr key={it.id}>
                              <td className="font-mono text-xs text-ink-dim">{it.row_number}</td>
                              <td className="font-mono text-xs">{it.nota_fiscal || '—'}</td>
                              <td className="font-mono text-xs text-ok">{it.cte_gerado || '—'}</td>
                              <td>
                                <span
                                  className={`pill ${
                                    it.status === 'Concluído'
                                      ? 'pill-success'
                                      : isErr
                                      ? 'pill-error'
                                      : 'pill-muted'
                                  }`}
                                >
                                  {it.status}
                                </span>
                              </td>
                              <td className="text-xs text-ink-muted">
                                {friendly ? friendly.title : it.message || '—'}
                                {it.screenshot_artifact_id && (
                                  <button
                                    onClick={() =>
                                      onOpenScreenshot(
                                        api.downloadArtifactUrl(detail.job.id, it.screenshot_artifact_id),
                                      )
                                    }
                                    className="ml-2 text-accent hover:underline cursor-pointer"
                                  >
                                    Ver tela
                                  </button>
                                )}
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function jobPill(st) {
  if (st === 'COMPLETED') return 'pill-success'
  if (st === 'RUNNING') return 'pill-primary'
  if (st === 'PAUSED') return 'pill-warning'
  if (st === 'FAILED' || st === 'CANCELLED') return 'pill-error'
  return 'pill-muted'
}

function jobStatusLabel(st) {
  const map = {
    PENDING: 'Pronto',
    RUNNING: 'Executando',
    PAUSED: 'Pausado',
    COMPLETED: 'Concluído',
    FAILED: 'Falhou',
    CANCELLED: 'Cancelado',
  }
  return map[st] || st
}

function formatDateTime(iso) {
  if (!iso) return '—'
  try {
    const dt = new Date(iso.endsWith('Z') ? iso : `${iso}Z`)
    return dt.toLocaleString('pt-BR', {
      day: '2-digit',
      month: '2-digit',
      year: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}
