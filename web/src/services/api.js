const RAW_BASE_PATH = (typeof window !== 'undefined' && window.LOGTUDO_BASE_PATH) || ''
const BASE_PATH = RAW_BASE_PATH === '__LOGTUDO_BASE_PATH__' ? '' : String(RAW_BASE_PATH).replace(/\/+$/, '')

export function withBasePath(path) {
  if (!path) return BASE_PATH || '/'
  if (!BASE_PATH) return path.startsWith('/') ? path : `/${path}`
  const trimmed = path.replace(/^\/+/, '')
  return `${BASE_PATH}/${trimmed}`
}

export const session = {
  getBrowserId() {
    try {
      let id = localStorage.getItem('logtudo_fat_session_id')
      if (!id) {
        id =
          typeof crypto !== 'undefined' && crypto.randomUUID
            ? crypto.randomUUID()
            : `sess-${Date.now()}-${Math.random().toString(16).slice(2)}`
        localStorage.setItem('logtudo_fat_session_id', id)
      }
      return id
    } catch {
      return 'default-session'
    }
  },
  getJobId() {
    try {
      return localStorage.getItem('logtudo_fat_active_job') || ''
    } catch {
      return ''
    }
  },
  setJobId(jobId) {
    try {
      if (jobId) localStorage.setItem('logtudo_fat_active_job', jobId)
      else localStorage.removeItem('logtudo_fat_active_job')
    } catch {}
  },
}

async function request(path, options = {}) {
  const headers = {
    'X-Session-Token': session.getBrowserId(),
    ...(options.headers || {}),
  }
  const res = await fetch(withBasePath(path), { ...options, headers })
  if (!res.ok) {
    let detail = `Erro ${res.status}`
    try {
      const data = await res.json()
      if (data?.detail) detail = data.detail
    } catch {}
    const err = new Error(detail)
    err.status = res.status
    throw err
  }
  const contentType = res.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    return res.json()
  }
  return res
}

export const api = {
  healthReady: () => request('/health/ready'),
  getConfig: () => request('/api/config'),
  saveConfig: (payload) =>
    request('/api/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getKnownErrors: () => request('/api/known-errors'),

  uploadAndValidate: (file, uf) => {
    const form = new FormData()
    form.append('file', file)
    if (uf) form.append('uf', uf)
    return request('/api/jobs/upload-and-validate', {
      method: 'POST',
      body: form,
    })
  },
  updateMapping: (jobId, columnMapping) =>
    request(`/api/jobs/${jobId}/mapping`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ column_mapping: columnMapping }),
    }),
  startJob: (jobId, payload) =>
    request(`/api/jobs/${jobId}/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  pauseJob: (jobId) => request(`/api/jobs/${jobId}/pause`, { method: 'POST' }),
  resumeJob: (jobId) => request(`/api/jobs/${jobId}/resume`, { method: 'POST' }),
  cancelJob: (jobId) => request(`/api/jobs/${jobId}/cancel`, { method: 'POST' }),

  listJobs: (limit = 100, offset = 0) => request(`/api/jobs?limit=${limit}&offset=${offset}`),
  getJob: (jobId) => request(`/api/jobs/${jobId}`),
  getJobArtifacts: (jobId) => request(`/api/jobs/${jobId}/artifacts`),
  downloadArtifactUrl: (jobId, artifactId) => withBasePath(`/api/jobs/${jobId}/download/${artifactId}`),
  exportCsvUrl: (jobId) => withBasePath(`/api/jobs/${jobId}/export`),

  getAdminSummary: () => request('/api/admin/summary'),
  getAdminJobs: (limit = 100) => request(`/api/admin/jobs?limit=${limit}`),
  getAdminJobDetail: (jobId) => request(`/api/admin/jobs/${jobId}`),
  getAdminJobSteps: (jobId) => request(`/api/admin/jobs/${jobId}/steps`),
  getAdminJobErrors: (jobId) => request(`/api/admin/jobs/${jobId}/errors`),
  getAdminBrowserLogs: (jobId) => request(`/api/admin/jobs/${jobId}/browser-logs`),
  getAdminArtifactUrl: (artifactId) => withBasePath(`/api/admin/artifacts/${artifactId}/file`),
  resetLogs: (password) =>
    request('/api/admin/reset-logs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    }),
}
