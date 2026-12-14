import React, { useEffect, useMemo, useRef, useState } from 'react'
import ConfirmEnvioModal from './ConfirmEnvioModal'
import StepperFases from './StepperFases'
import TerminalLogs from './TerminalLogs'
import { api } from '../services/api'
import { templateConfig } from '../template.config'
import { formatUserFriendlyError } from '../utils/formatError'

export default function TabFaturamento({
  config,
  onSaveCreds,
  currentJob,
  jobItems = [],
  jobArtifacts = [],
  logs = [],
  activeItem,
  currentPhase,
  isProcessing,
  isPaused,
  hasActiveJob,
  preValidationReport,
  knownErrors = {},
  onUploadAndValidate,
  onUpdateMapping,
  onStartJob,
  onPauseJob,
  onResumeJob,
  onCancelJob,
  onResetPreValidation,
  onClearLogs,
  onOpenScreenshot,
}) {
  const [dragOver, setDragOver] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [loginInput, setLoginInput] = useState(config?.login || '')
  const [senhaInput, setSenhaInput] = useState(config?.senha || '')
  const [ufInput, setUfInput] = useState(config?.uf || 'Bahia')
  const [showPass, setShowPass] = useState(false)
  const [credsEditing, setCredsEditing] = useState(false)
  const [savingCreds, setSavingCreds] = useState(false)

  const [executeEnvios, setExecuteEnvios] = useState(false)
  const [confirmModalOpen, setConfirmModalOpen] = useState(false)
  const [showMapping, setShowMapping] = useState(false)
  const [draftMapping, setDraftMapping] = useState({})
  const [savingMapping, setSavingMapping] = useState(false)

  const [selectedItem, setSelectedItem] = useState(null)
  const [externalFilter, setExternalFilter] = useState('TODOS')

  const fileInputRef = useRef(null)
  const credsSaved = Boolean(config?.login && config?.senha)

  useEffect(() => {
    if (config?.login !== undefined) setLoginInput(config.login || '')
    if (config?.senha !== undefined) setSenhaInput(config.senha || '')
    if (config?.uf) setUfInput(config.uf)
  }, [config?.login, config?.senha, config?.uf])

  useEffect(() => {
    if (preValidationReport) {
      setDraftMapping(preValidationReport.auto_mapping || {})
      setShowMapping(!preValidationReport.is_valid)
    }
  }, [preValidationReport])

  const handleFile = async (file) => {
    setUploading(true)
    try {
      await onUploadAndValidate(file, ufInput)
    } finally {
      setUploading(false)
    }
  }

  const handleFileDrop = async (e) => {
    e.preventDefault()
    setDragOver(false)
    const files = e.dataTransfer?.files
    if (files?.length) await handleFile(files[0])
  }

  const handleFileChange = async (e) => {
    const files = e.target.files
    if (files?.length) await handleFile(files[0])
    e.target.value = ''
  }

  const handleSaveCredsClick = () => {
    setSavingCreds(true)
    try {
      onSaveCreds({
        ...config,
        login: loginInput.trim(),
        senha: senhaInput,
        uf: ufInput,
      })
      setCredsEditing(false)
    } finally {
      setTimeout(() => setSavingCreds(false), 250)
    }
  }

  const handleSaveMappingClick = async () => {
    if (!currentJob?.id) return
    setSavingMapping(true)
    try {
      await onUpdateMapping(currentJob.id, draftMapping)
      setShowMapping(false)
    } finally {
      setSavingMapping(false)
    }
  }

  const triggerStart = () => {
    if (!currentJob?.id) return
    if (executeEnvios) {
      setConfirmModalOpen(true)
      return
    }
    doStart()
  }

  const doStart = () => {
    setConfirmModalOpen(false)
    onStartJob(currentJob.id, {
      username: loginInput.trim() || config?.login,
      password: senhaInput || config?.senha,
      uf: ufInput || config?.uf || 'Bahia',
      execute_envios: executeEnvios,
      column_mapping: draftMapping,
    })
  }

  const done = currentJob?.success_count || 0
  const failed = currentJob?.error_count || 0
  const total = currentJob?.total_items || 0
  const pct = total ? Math.round(((done + failed) / total) * 100) : 0
  const jobFinished = currentJob && ['COMPLETED', 'FAILED', 'CANCELLED'].includes(currentJob.status)

  const processedArtifact = useMemo(() => {
    return (
      jobArtifacts.find((a) => a.type === 'planilha_preenchida') ||
      jobArtifacts.find((a) => a.type === 'planilha_tratada') ||
      null
    )
  }, [jobArtifacts])

  const detectedCount = preValidationReport?.detected_columns_count ?? 0
  const requiredCount = preValidationReport?.total_required_columns ?? templateConfig.requiredColumns.length
  const missingColumns = preValidationReport?.missing_columns || []
  const invalidCount = preValidationReport?.invalid_rows_count ?? currentJob?.invalid_count ?? 0
  const validCount = preValidationReport?.valid_rows_count ?? Math.max(0, total - invalidCount)

  return (
    <div className="space-y-5">
      {/* LINHA 1: Credenciais & UF + Planilha de Faturamento */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Card Credenciais do ERP */}
        <div className="card-panel p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
              Credenciais do ERP &amp; UF
            </h3>
            {credsSaved && !hasActiveJob && (
              <button
                onClick={() => setCredsEditing((v) => !v)}
                className="text-[11px] text-accent hover:underline cursor-pointer"
              >
                {credsEditing ? 'Fechar' : 'Editar'}
              </button>
            )}
          </div>

          {credsSaved && !credsEditing ? (
            <div className="space-y-3">
              <div className="flex items-center gap-3 p-3 rounded-lg bg-raised border border-edge">
                <span className="w-2.5 h-2.5 rounded-full bg-ok shrink-0" />
                <div className="flex-1 min-w-0">
                  <p className="text-xs text-ink-muted">Conectado como</p>
                  <p className="font-mono text-sm font-semibold text-ink truncate">
                    {config.login}
                  </p>
                </div>
                <span className="pill pill-primary">{ufInput}</span>
              </div>
              <p className="text-[11px] text-ink-dim">
                Pronto para autenticar no BSoft. Clique em <b>Editar</b> se precisar trocar usuário, senha ou UF.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-ink-muted mb-1">
                    Usuário BSoft
                  </label>
                  <input
                    type="text"
                    value={loginInput}
                    onChange={(e) => setLoginInput(e.target.value)}
                    placeholder="Seu login do BSoft"
                    className="input-field font-mono"
                    autoComplete="username"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-ink-muted mb-1">
                    UF da Operação
                  </label>
                  <select
                    value={ufInput}
                    onChange={(e) => setUfInput(e.target.value)}
                    className="input-field"
                  >
                    {templateConfig.ufs.map((uf) => (
                      <option key={uf} value={uf}>
                        {uf}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-ink-muted mb-1">
                  Senha BSoft
                </label>
                <div className="relative">
                  <input
                    type={showPass ? 'text' : 'password'}
                    value={senhaInput}
                    onChange={(e) => setSenhaInput(e.target.value)}
                    placeholder="••••••••"
                    className="input-field font-mono pr-16"
                    autoComplete="current-password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPass((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] text-ink-muted hover:text-ink cursor-pointer"
                  >
                    {showPass ? 'Ocultar' : 'Mostrar'}
                  </button>
                </div>
              </div>
              <button
                onClick={handleSaveCredsClick}
                disabled={savingCreds || !loginInput.trim() || !senhaInput}
                className="btn btn-primary w-full"
              >
                {savingCreds ? 'Salvando…' : 'Salvar credenciais'}
              </button>
            </div>
          )}
        </div>

        {/* Card Planilha de Faturamento */}
        <div className="card-panel p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
              Planilha de Faturamento
            </h3>
            {currentJob && !hasActiveJob && (
              <button
                onClick={onResetPreValidation}
                className="text-[11px] text-ink-muted hover:text-ink cursor-pointer"
              >
                Trocar planilha
              </button>
            )}
          </div>

          {currentJob || preValidationReport ? (
            <div className="space-y-3">
              <div className="flex items-center gap-3 p-3 rounded-lg bg-raised border border-edge">
                <FileIcon />
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-semibold text-ink truncate">
                    {preValidationReport?.filename || currentJob?.filename || 'Planilha carregada'}
                  </p>
                  <p className="font-mono text-[11px] text-ink-muted">
                    {total} linha{total === 1 ? '' : 's'} detectada{total === 1 ? '' : 's'} · {validCount} pronta{validCount === 1 ? '' : 's'}
                  </p>
                </div>
              </div>

              {/* Validação prévia das 6 colunas */}
              {preValidationReport && (
                <div
                  className={`p-3 rounded-lg border ${
                    preValidationReport.is_valid && invalidCount === 0
                      ? 'border-ok/30 bg-ok/5'
                      : 'border-warn/30 bg-warn/5'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <p
                      className={`text-xs font-semibold ${
                        preValidationReport.is_valid ? 'text-ok' : 'text-warn'
                      }`}
                    >
                      Validação do Lote: {detectedCount} de {requiredCount} colunas identificadas automaticamente
                    </p>
                    <button
                      type="button"
                      onClick={() => setShowMapping((v) => !v)}
                      className="text-[11px] text-accent hover:underline cursor-pointer shrink-0"
                    >
                      {showMapping ? 'Ocultar colunas' : 'Revisar colunas'}
                    </button>
                  </div>
                  {invalidCount > 0 && (
                    <p className="text-[11px] text-warn mt-1">
                      <b>{invalidCount}</b> linha{invalidCount === 1 ? '' : 's'} com dados faltantes — marcadas como{' '}
                      <b>Falha na Validação</b>.
                    </p>
                  )}
                </div>
              )}

              {/* Mapeamento recolhível (abre sozinho se faltar coluna) */}
              {showMapping && preValidationReport?.headers && (
                <div className="p-3 rounded-lg bg-raised border border-edge space-y-2.5">
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {templateConfig.requiredColumns.map((col) => {
                      const isMissing = missingColumns.includes(col.key)
                      const val = draftMapping[col.key]
                      return (
                        <div key={col.key}>
                          <label
                            className={`block text-[10px] font-semibold mb-1 ${
                              isMissing ? 'text-warn' : 'text-ink-muted'
                            }`}
                          >
                            {col.label} {isMissing ? '(Faltando)' : ''}
                          </label>
                          <select
                            value={val !== undefined && val !== null ? String(val) : ''}
                            onChange={(e) => {
                              const nextVal = e.target.value === '' ? -1 : Number(e.target.value)
                              setDraftMapping((prev) => ({ ...prev, [col.key]: nextVal }))
                            }}
                            disabled={hasActiveJob}
                            className={`input-field text-[11px] py-1 px-2 ${
                              isMissing ? 'border-warn' : ''
                            }`}
                          >
                            <option value="">Selecionar…</option>
                            {preValidationReport.headers.map((h, i) => (
                              <option key={`${h}-${i}`} value={i}>
                                {h || `Coluna ${i + 1}`}
                              </option>
                            ))}
                          </select>
                        </div>
                      )
                    })}
                  </div>
                  {!hasActiveJob && currentJob?.status === 'PENDING' && (
                    <button
                      onClick={handleSaveMappingClick}
                      disabled={savingMapping}
                      className="btn btn-secondary text-xs w-full"
                    >
                      {savingMapping ? 'Atualizando validação…' : 'Aplicar mapeamento de colunas'}
                    </button>
                  )}
                </div>
              )}

              {/* Modo de Execução claro para não-técnicos */}
              {!hasActiveJob && !jobFinished && (
                <div className="space-y-2.5">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setExecuteEnvios(false)}
                      className={`text-left p-2.5 rounded-lg border transition-colors cursor-pointer ${
                        !executeEnvios
                          ? 'border-accent bg-accent-soft'
                          : 'border-edge bg-app hover:border-edge-strong'
                      }`}
                    >
                      <p className="text-xs font-semibold text-ink">Modo Teste (Seguro)</p>
                      <p className="text-[10px] text-ink-muted mt-0.5">
                        Lança e valida sem enviar CT-es no BSoft
                      </p>
                    </button>
                    <button
                      type="button"
                      onClick={() => setExecuteEnvios(true)}
                      className={`text-left p-2.5 rounded-lg border transition-colors cursor-pointer ${
                        executeEnvios
                          ? 'border-warn bg-warn/10'
                          : 'border-edge bg-app hover:border-edge-strong'
                      }`}
                    >
                      <p className="text-xs font-semibold text-ink">Modo Produção (Envios)</p>
                      <p className="text-[10px] text-ink-muted mt-0.5">
                        Executa os envios reais no BSoft
                      </p>
                    </button>
                  </div>

                  <button
                    onClick={triggerStart}
                    className="btn btn-primary w-full"
                    disabled={
                      uploading ||
                      !credsSaved ||
                      (preValidationReport && !preValidationReport.is_valid)
                    }
                  >
                    {!credsSaved
                      ? 'Salve suas credenciais do BSoft para iniciar'
                      : preValidationReport && !preValidationReport.is_valid
                      ? 'Corrija as colunas faltantes antes de iniciar'
                      : executeEnvios
                      ? 'Iniciar execução (Com Envios)'
                      : 'Iniciar execução (Modo Teste)'}
                  </button>
                </div>
              )}

              {jobFinished && (
                <button onClick={onResetPreValidation} className="btn btn-secondary w-full">
                  Carregar nova planilha
                </button>
              )}
            </div>
          ) : (
            <>
              <input
                ref={fileInputRef}
                type="file"
                accept={templateConfig.acceptedExtensions}
                onChange={handleFileChange}
                style={{ display: 'none' }}
              />
              <div
                onDragOver={(e) => {
                  e.preventDefault()
                  setDragOver(true)
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={handleFileDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`flex flex-col items-center justify-center py-10 px-4 rounded-lg border-2 border-dashed cursor-pointer transition-colors ${
                  dragOver
                    ? 'border-accent bg-accent-soft'
                    : 'border-edge hover:border-edge-strong bg-app'
                }`}
              >
                {uploading ? (
                  <>
                    <div className="w-6 h-6 border-2 border-accent border-t-transparent rounded-full animate-spin mb-3" />
                    <p className="text-xs text-ink-muted">Validando planilha…</p>
                  </>
                ) : (
                  <>
                    <UploadIcon />
                    <p className="text-xs text-ink mt-3 font-medium text-center">
                      Arraste a planilha .xlsx aqui ou clique para selecionar
                    </p>
                    <p className="text-[11px] text-ink-dim mt-1 text-center">
                      As 6 colunas e linhas são validadas automaticamente após o envio
                    </p>
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      {/* LINHA 2 + 3: Lote Ativo + Console & Itens do Lote */}
      {currentJob ? (
        <>
          <div className="card-panel p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-edge">
              <div className="flex items-center gap-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
                  Lote Ativo
                </h3>
                <span
                  className={`pill ${
                    isProcessing && !isPaused
                      ? 'pill-success'
                      : isPaused
                      ? 'pill-warning'
                      : jobFinished
                      ? currentJob.status === 'COMPLETED'
                        ? 'pill-success'
                        : 'pill-error'
                      : 'pill-primary'
                  }`}
                >
                  {isProcessing && !isPaused
                    ? 'Executando'
                    : isPaused
                    ? 'Pausado'
                    : jobFinished
                    ? statusLabel(currentJob.status)
                    : 'Pronto'}
                </span>
                <span className="font-mono text-xs text-ink-muted truncate max-w-[240px]" title={currentJob.id}>
                  {currentJob.id}
                </span>
                <span className="pill pill-muted">
                  {currentJob.executar_envios ? 'Produção' : 'Teste'}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {isProcessing && !isPaused && (
                  <button onClick={onPauseJob} className="btn btn-warning">
                    Pausar
                  </button>
                )}
                {isPaused && (
                  <button onClick={onResumeJob} className="btn btn-primary">
                    Retomar
                  </button>
                )}
                {isProcessing && (
                  <button onClick={onCancelJob} className="btn btn-danger">
                    Cancelar
                  </button>
                )}
                {processedArtifact && (
                  <a
                    href={api.downloadArtifactUrl(currentJob.id, processedArtifact.id)}
                    className="btn btn-success"
                  >
                    Baixar Planilha Atualizada (.xlsx)
                  </a>
                )}
                {failed > 0 && (
                  <button
                    onClick={() => setExternalFilter('Erro')}
                    className="btn btn-danger"
                  >
                    Filtrar apenas erros ({failed})
                  </button>
                )}
              </div>
            </div>

            <div className="py-4">
              <div className="flex items-baseline justify-between mb-2">
                <span className="font-mono text-sm text-ink">
                  <b className="text-ink font-bold">{done}</b>
                  <span className="text-ink-dim">/{total}</span>
                  <span className="text-ink-muted text-xs ml-2">
                    itens ({failed} falha{failed === 1 ? '' : 's'})
                  </span>
                </span>
                <span className="font-mono text-lg font-bold text-accent">{pct}%</span>
              </div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${pct}%` }} />
              </div>
            </div>

            <StepperFases currentPhase={currentPhase} activeItem={activeItem} />
          </div>

          {/* LINHA 3: Console de Execução + Itens do Lote */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
            <TerminalLogs
              logs={logs}
              isLive={isProcessing && !isPaused}
              onClear={onClearLogs}
            />

            <ItemsTable
              items={jobItems}
              selectedItem={selectedItem}
              onSelect={setSelectedItem}
              activeItem={activeItem}
              externalFilter={externalFilter}
              onFilterChange={setExternalFilter}
            />
          </div>
        </>
      ) : (
        <div className="card-panel p-10 text-center mt-5">
          <p className="text-sm font-semibold text-ink mb-1.5">Nenhum lote em andamento</p>
          <p className="text-xs text-ink-muted max-w-md mx-auto">
            Informe suas credenciais do BSoft, escolha a UF e arraste a planilha acima. A validação
            prévia confirma todas as colunas antes de liberar o botão <b className="text-ink">Iniciar execução</b>.
          </p>
        </div>
      )}

      {/* Drawer de detalhes do item (DET.) */}
      <ItemDetailDrawer
        item={selectedItem}
        jobId={currentJob?.id}
        knownErrors={knownErrors}
        onClose={() => setSelectedItem(null)}
        onOpenScreenshot={onOpenScreenshot}
      />

      <ConfirmEnvioModal
        open={confirmModalOpen}
        totalValid={validCount}
        filename={preValidationReport?.filename || currentJob?.filename}
        uf={ufInput}
        onCancel={() => setConfirmModalOpen(false)}
        onConfirm={doStart}
      />
    </div>
  )
}

function ItemsTable({
  items,
  selectedItem,
  onSelect,
  activeItem,
  externalFilter,
  onFilterChange,
}) {
  const [search, setSearch] = useState('')
  const statusFilter = externalFilter || 'TODOS'

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return items.filter((it) => {
      const matchSearch =
        !q ||
        String(it.nota_fiscal || '').toLowerCase().includes(q) ||
        String(it.tipo_adc || '').toLowerCase().includes(q) ||
        String(it.transporte || '').toLowerCase().includes(q) ||
        String(it.cte_gerado || '').toLowerCase().includes(q)
      const matchStatus = statusFilter === 'TODOS' || it.status === statusFilter
      return matchSearch && matchStatus
    })
  }, [items, search, statusFilter])

  return (
    <div className="card-panel flex flex-col overflow-hidden" style={{ height: 520 }}>
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-edge">
        <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted shrink-0">
          Itens do Lote
        </h3>
        <div className="flex items-center gap-2 flex-1 justify-end">
          <input
            type="text"
            placeholder="NF, tipo ADC, transporte…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="input-field text-[11px] py-1 px-2.5 w-44"
          />
          <select
            value={statusFilter}
            onChange={(e) => onFilterChange(e.target.value)}
            className="input-field text-[11px] py-1 px-2 w-36 font-mono"
          >
            <option value="TODOS">TODOS</option>
            <option value="Pendente">Pendente</option>
            <option value="Em Processamento">Em Processamento</option>
            <option value="Concluído">Concluído</option>
            <option value="Erro">Erro</option>
            <option value="Falha na Validação">Falha na Validação</option>
          </select>
        </div>
      </div>

      <div className="overflow-y-auto flex-1">
        <table className="custom-table">
          <thead>
            <tr>
              <th>Linha</th>
              <th>Nota Fiscal</th>
              <th>Tipo ADC / Transp.</th>
              <th>Valor</th>
              <th>Status</th>
              <th className="text-right">Det.</th>
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 ? (
              <tr>
                <td colSpan="6" className="text-center py-10 text-ink-dim italic text-xs">
                  Nenhum item corresponde ao filtro atual.
                </td>
              </tr>
            ) : (
              filtered.map((it) => {
                const isActive = activeItem?.row_number === it.row_number
                const isSelected = selectedItem?.id === it.id
                return (
                  <tr
                    key={it.id}
                    onClick={() => onSelect(it)}
                    className={`cursor-pointer ${isSelected ? 'row-selected' : ''} ${
                      isActive ? 'bg-accent-soft' : ''
                    }`}
                  >
                    <td className="font-mono text-xs text-ink-dim">{it.row_number}</td>
                    <td className="font-mono text-xs font-semibold text-ink">
                      {it.nota_fiscal || '—'}
                      {it.cte_gerado ? (
                        <div className="text-[10px] text-ok font-normal">CT-e {it.cte_gerado}</div>
                      ) : null}
                    </td>
                    <td>
                      <div className="text-xs font-medium text-ink">
                        {it.tipo_adc || 'NÃO INFORMADO'}
                      </div>
                      <div className="font-mono text-[10px] text-ink-dim">
                        {it.transporte || 'SEM TRANSPORTE'}
                      </div>
                    </td>
                    <td className="font-mono text-xs text-ink-muted">{it.valor_cte || '—'}</td>
                    <td>
                      <span className={`pill ${itemStatusPill(it.status)}`}>{it.status}</span>
                    </td>
                    <td className="text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onSelect(it)
                        }}
                        className="text-ink-muted hover:text-accent cursor-pointer p-1"
                        title="Ver detalhes"
                      >
                        <EyeIcon />
                      </button>
                    </td>
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ItemDetailDrawer({ item, jobId, knownErrors, onClose, onOpenScreenshot }) {
  if (!item) return null

  const hasIssue = item.status === 'Erro' || item.status === 'Falha na Validação'
  const friendly = hasIssue
    ? formatUserFriendlyError(item.raw_error || item.message, knownErrors)
    : null

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex justify-end animate-fadeIn" onClick={onClose}>
      <div
        className="w-full max-w-md bg-surface border-l border-edge h-full overflow-y-auto p-5 space-y-5 animate-slideLeft"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between pb-3 border-b border-edge">
          <div>
            <span className="text-[10px] font-bold uppercase tracking-wider text-ink-dim">
              Linha {item.row_number}
            </span>
            <h3 className="text-base font-bold text-ink font-mono">
              NF {item.nota_fiscal || 'Não informada'}
            </h3>
          </div>
          <button onClick={onClose} className="btn btn-secondary text-xs">
            Fechar
          </button>
        </div>

        <div className="flex items-center justify-between">
          <span className={`pill ${itemStatusPill(item.status)}`}>{item.status}</span>
          {item.cte_gerado && (
            <span className="font-mono text-xs font-semibold text-ok">CT-e: {item.cte_gerado}</span>
          )}
        </div>

        <div className="rounded-lg bg-raised border border-edge p-3.5 space-y-2 text-xs">
          <DetailRow label="Tipo ADC" value={item.tipo_adc} />
          <DetailRow label="Valor CT-e" value={item.valor_cte} />
          <DetailRow label="Transporte" value={item.transporte} />
          <DetailRow label="Senha Ravex" value={item.senha_ravex} />
        </div>

        {friendly ? (
          <div className="space-y-3">
            <div className="p-3.5 rounded-lg border border-bad/30 bg-bad/5 space-y-1">
              <p className="text-[10px] font-bold uppercase tracking-wider text-bad">
                O que aconteceu
              </p>
              <p className="text-xs font-semibold text-ink">{friendly.title}</p>
              <p className="text-xs text-ink-muted leading-relaxed">{friendly.whatHappened}</p>
            </div>

            <div className="p-3.5 rounded-lg border border-accent/30 bg-accent-soft space-y-1">
              <p className="text-[10px] font-bold uppercase tracking-wider text-accent">
                Como resolver
              </p>
              <p className="text-xs text-ink leading-relaxed">{friendly.howToFix}</p>
            </div>

            {friendly.raw && (
              <details className="rounded-lg border border-edge bg-raised p-3 text-xs">
                <summary className="cursor-pointer text-ink-muted font-medium">
                  Detalhes técnicos (para suporte)
                </summary>
                <pre className="mt-2 font-mono text-[11px] text-ink-dim whitespace-pre-wrap break-all">
                  {friendly.raw}
                </pre>
              </details>
            )}
          </div>
        ) : (
          <div className="p-3.5 rounded-lg border border-edge bg-raised text-xs text-ink-muted">
            {item.message || 'Nenhuma observação registrada.'}
          </div>
        )}

        {item.screenshot_artifact_id && jobId && (
          <button
            onClick={() =>
              onOpenScreenshot(api.downloadArtifactUrl(jobId, item.screenshot_artifact_id))
            }
            className="btn btn-secondary w-full"
          >
            Visualizar Screenshot do Erro
          </button>
        )}
      </div>
    </div>
  )
}

function DetailRow({ label, value }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="text-ink-muted">{label}:</span>
      <span className="font-mono text-ink text-right">{value || '—'}</span>
    </div>
  )
}

function itemStatusPill(st) {
  if (st === 'Concluído') return 'pill-success'
  if (st === 'Em Processamento') return 'pill-primary'
  if (st === 'Erro' || st === 'Falha na Validação') return 'pill-error'
  return 'pill-muted'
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
  return map[st] || st
}

function FileIcon() {
  return (
    <div className="w-9 h-9 rounded-lg bg-accent-soft text-accent flex items-center justify-center shrink-0">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
      </svg>
    </div>
  )
}

function UploadIcon() {
  return (
    <div className="w-10 h-10 rounded-full bg-raised border border-edge flex items-center justify-center text-accent">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
        <polyline points="17 8 12 3 7 8" />
        <line x1="12" y1="3" x2="12" y2="15" />
      </svg>
    </div>
  )
}

function EyeIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  )
}
