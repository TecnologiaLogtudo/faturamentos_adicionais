import React, { useEffect, useRef, useState } from 'react'
import ScreenshotModal from './components/ScreenshotModal'
import Sidebar from './components/Sidebar'
import TabAdmin from './components/TabAdmin'
import TabFaturamento from './components/TabFaturamento'
import TabHistorico from './components/TabHistorico'
import Toast from './components/Toast'
import { ThemeProvider } from './context/ThemeContext'
import { api, session } from './services/api'
import { JobSocket } from './services/websocket'

export default function App() {
  const [activeTab, setActiveTab] = useState('faturamento')
  const [config, setConfig] = useState(() => {
    try {
      const saved = localStorage.getItem('logtudo_fat_creds')
      return saved ? JSON.parse(saved) : { login: '', senha: '', uf: 'Bahia' }
    } catch {
      return { login: '', senha: '', uf: 'Bahia' }
    }
  })
  const [runtimeConfig, setRuntimeConfig] = useState(null)
  const [knownErrors, setKnownErrors] = useState({})

  const [jobs, setJobs] = useState([])
  const [currentJob, setCurrentJob] = useState(null)
  const [jobItems, setJobItems] = useState([])
  const [jobArtifacts, setJobArtifacts] = useState([])
  const [logs, setLogs] = useState([])
  const [activeItem, setActiveItem] = useState(null)
  const [currentPhase, setCurrentPhase] = useState('F1')
  const [isProcessing, setIsProcessing] = useState(false)
  const [isPaused, setIsPaused] = useState(false)
  const [isConnected, setIsConnected] = useState(false)
  const [preValidationReport, setPreValidationReport] = useState(null)

  const [screenshotModalUrl, setScreenshotModalUrl] = useState(null)
  const [toast, setToast] = useState(null)
  const socketRef = useRef(null)

  const showToast = (message, type = 'info') => {
    setToast({ message, type, id: Date.now() })
  }

  const loadJobs = async () => {
    try {
      const res = await api.listJobs(100, 0)
      setJobs(res.jobs || [])
      return res.jobs || []
    } catch {
      return []
    }
  }

  const loadJobDetail = async (jobId) => {
    if (!jobId) return
    try {
      const details = await api.getJob(jobId)
      if (details?.job) {
        setCurrentJob(details.job)
        setJobItems(details.items || [])
        setJobArtifacts(details.artifacts || [])
        if (details.logs?.length) setLogs(details.logs)
        if (details.job.current_phase) setCurrentPhase(details.job.current_phase)
        setIsProcessing(['RUNNING', 'PAUSED'].includes(details.job.status))
        setIsPaused(details.job.status === 'PAUSED')
      }
    } catch {}
  }

  useEffect(() => {
    const init = async () => {
      try {
        const [jobsList, cfg, ke] = await Promise.all([
          loadJobs(),
          api.getConfig().catch(() => null),
          api.getKnownErrors().catch(() => ({})),
        ])
        if (cfg) {
          setRuntimeConfig(cfg)
          setConfig((prev) => ({ ...prev, uf: prev.uf || cfg.default_uf || 'Bahia' }))
        }
        if (ke) setKnownErrors(ke)
        setIsConnected(true)

        const myJobId = session.getJobId()
        const browserId = session.getBrowserId()
        const running = jobsList.find(
          (j) =>
            (j.status === 'RUNNING' || j.status === 'PAUSED') &&
            ((myJobId && j.id === myJobId) || (j.session_token && j.session_token === browserId)),
        )
        if (running) {
          await loadJobDetail(running.id)
        }
      } catch {
        setIsConnected(false)
      }
    }
    init()
  }, [])

  // WebSocket + resync REST
  useEffect(() => {
    if (!currentJob?.id) {
      socketRef.current?.close()
      socketRef.current = null
      return
    }

    const socket = new JobSocket(
      currentJob.id,
      (event) => {
        if (!event?.type) return
        if (event.type === 'log' && event.data) {
          setLogs((prev) => [...prev.slice(-499), event.data])
        } else if (event.type === 'phase' && event.data) {
          if (event.data.phase) setCurrentPhase(event.data.phase)
          if (event.data.active_item !== undefined) setActiveItem(event.data.active_item)
        } else if (event.type === 'item' && event.data) {
          setJobItems((prev) =>
            prev.map((it) => (it.id === event.data.id ? { ...it, ...event.data } : it)),
          )
        } else if (event.type === 'progress' && event.data) {
          const st = event.data.status
          setCurrentJob((prev) =>
            prev
              ? {
                  ...prev,
                  status: st || prev.status,
                  current_phase: event.data.current_phase || prev.current_phase,
                  success_count: event.data.success_count ?? prev.success_count,
                  error_count: event.data.error_count ?? prev.error_count,
                  total_items: event.data.total_items ?? prev.total_items,
                }
              : prev,
          )
          if (event.data.current_phase) setCurrentPhase(event.data.current_phase)
          if (event.data.active_item !== undefined) setActiveItem(event.data.active_item)
          if (st === 'RUNNING') {
            setIsProcessing(true)
            setIsPaused(false)
          } else if (st === 'PAUSED') {
            setIsProcessing(true)
            setIsPaused(true)
          } else if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(st)) {
            setIsProcessing(false)
            setIsPaused(false)
            loadJobDetail(currentJob.id)
            loadJobs()
          }
        }
      },
      () => loadJobDetail(currentJob.id),
    )
    socketRef.current = socket
    return () => socket.close()
  }, [currentJob?.id])

  // Polling de segurança enquanto ativo
  useEffect(() => {
    if (!currentJob?.id || !isProcessing) return
    const timer = setInterval(() => {
      loadJobDetail(currentJob.id)
    }, 2500)
    return () => clearInterval(timer)
  }, [currentJob?.id, isProcessing])

  const handleSaveCreds = (next) => {
    setConfig(next)
    try {
      localStorage.setItem('logtudo_fat_creds', JSON.stringify(next))
    } catch {}
    showToast('Credenciais salvas para esta sessão.', 'success')
  }

  const handleUploadAndValidate = async (file, uf) => {
    try {
      const res = await api.uploadAndValidate(file, uf)
      setPreValidationReport(res)
      setCurrentJob(res.job)
      setJobItems(res.items || [])
      setJobArtifacts([])
      setLogs([])
      setActiveItem(null)
      setCurrentPhase('F1')
      session.setJobId(res.job_id)
      showToast(
        `Planilha validada: ${res.valid_rows_count} prontas, ${res.invalid_rows_count} com falha.`,
        res.is_valid ? 'success' : 'warning',
      )
      loadJobs()
    } catch (err) {
      showToast(err.message || 'Erro ao validar planilha.', 'error')
    }
  }

  const handleUpdateMapping = async (jobId, columnMapping) => {
    try {
      const res = await api.updateMapping(jobId, columnMapping)
      setPreValidationReport((prev) => ({ ...(prev || {}), ...res }))
      setCurrentJob(res.job)
      setJobItems(res.items || [])
      showToast('Mapeamento atualizado com sucesso.', res.is_valid ? 'success' : 'warning')
    } catch (err) {
      showToast(err.message || 'Erro ao atualizar mapeamento.', 'error')
    }
  }

  const handleStartJob = async (jobId, payload) => {
    try {
      await api.startJob(jobId, payload)
      setIsProcessing(true)
      setIsPaused(false)
      setCurrentPhase('F2')
      session.setJobId(jobId)
      await loadJobDetail(jobId)
      showToast('Execução iniciada!', 'success')
    } catch (err) {
      showToast(err.message || 'Não foi possível iniciar o lote.', 'error')
    }
  }

  const handlePauseJob = async () => {
    if (!currentJob?.id) return
    try {
      await api.pauseJob(currentJob.id)
      setIsPaused(true)
      showToast('Lote pausado.', 'warning')
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const handleResumeJob = async () => {
    if (!currentJob?.id) return
    try {
      await api.resumeJob(currentJob.id)
      setIsPaused(false)
      showToast('Lote retomado.', 'info')
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const handleCancelJob = async () => {
    if (!currentJob?.id) return
    try {
      await api.cancelJob(currentJob.id)
      setIsProcessing(false)
      setIsPaused(false)
      await loadJobDetail(currentJob.id)
      showToast('Execução cancelada.', 'warning')
    } catch (err) {
      showToast(err.message, 'error')
    }
  }

  const handleResetPreValidation = () => {
    setPreValidationReport(null)
    setCurrentJob(null)
    setJobItems([])
    setJobArtifacts([])
    setLogs([])
    setActiveItem(null)
    setCurrentPhase('F1')
    session.setJobId('')
  }

  const total = currentJob?.total_items || 0
  const done = currentJob?.success_count || 0
  const progress = total ? done / total : 0

  return (
    <ThemeProvider>
      <div className="min-h-screen flex bg-app text-ink">
        <Sidebar
          activeTab={activeTab}
          setActiveTab={setActiveTab}
          isConnected={isConnected}
          currentJob={currentJob}
          isProcessing={isProcessing}
          isPaused={isPaused}
          progress={progress}
          activeItem={activeItem}
          onGoToJob={() => setActiveTab('faturamento')}
        />

        <main className="flex-1 min-w-0 p-6 overflow-y-auto">
          {activeTab === 'faturamento' && (
            <TabFaturamento
              config={config}
              onSaveCreds={handleSaveCreds}
              currentJob={currentJob}
              jobItems={jobItems}
              jobArtifacts={jobArtifacts}
              logs={logs}
              activeItem={activeItem}
              currentPhase={currentPhase}
              isProcessing={isProcessing}
              isPaused={isPaused}
              hasActiveJob={isProcessing}
              preValidationReport={preValidationReport}
              knownErrors={knownErrors}
              onUploadAndValidate={handleUploadAndValidate}
              onUpdateMapping={handleUpdateMapping}
              onStartJob={handleStartJob}
              onPauseJob={handlePauseJob}
              onResumeJob={handleResumeJob}
              onCancelJob={handleCancelJob}
              onResetPreValidation={handleResetPreValidation}
              onClearLogs={() => setLogs([])}
              onOpenScreenshot={setScreenshotModalUrl}
            />
          )}

          {activeTab === 'historico' && (
            <TabHistorico
              jobs={jobs}
              knownErrors={knownErrors}
              onSelectJob={async (jobId) => {
                await loadJobDetail(jobId)
                setPreValidationReport(null)
                setActiveTab('faturamento')
              }}
              onOpenScreenshot={setScreenshotModalUrl}
            />
          )}

          {activeTab === 'admin' && (
            <TabAdmin
              jobs={jobs}
              runtimeConfig={runtimeConfig}
              onConfigUpdated={setRuntimeConfig}
              showToast={showToast}
            />
          )}
        </main>

        <Toast toast={toast} onClose={() => setToast(null)} />
        <ScreenshotModal url={screenshotModalUrl} onClose={() => setScreenshotModalUrl(null)} />
      </div>
    </ThemeProvider>
  )
}
