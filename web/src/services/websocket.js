import { withBasePath } from './api'

export class JobSocket {
  constructor(jobId, onEvent, onReconnect) {
    this.jobId = jobId
    this.onEvent = onEvent
    this.onReconnect = onReconnect
    this.ws = null
    this.closedByUser = false
    this.attempt = 0
    this.timer = null
    this.connect()
  }

  connect() {
    if (this.closedByUser || !this.jobId) return
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsPath = withBasePath(`/ws/jobs/${this.jobId}`)
    const url = `${proto}//${window.location.host}${wsPath}`

    try {
      this.ws = new WebSocket(url)
    } catch {
      this.scheduleReconnect()
      return
    }

    this.ws.onopen = () => {
      const wasReconnect = this.attempt > 0
      this.attempt = 0
      if (wasReconnect && this.onReconnect) {
        this.onReconnect()
      }
    }

    this.ws.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data)
        if (this.onEvent) this.onEvent(parsed)
      } catch {}
    }

    this.ws.onclose = () => {
      if (!this.closedByUser) {
        this.scheduleReconnect()
      }
    }

    this.ws.onerror = () => {
      try {
        this.ws?.close()
      } catch {}
    }
  }

  scheduleReconnect() {
    if (this.closedByUser) return
    this.attempt += 1
    const delay = Math.min(10000, 1000 * Math.pow(1.5, Math.min(this.attempt, 6)))
    this.timer = setTimeout(() => this.connect(), delay)
  }

  close() {
    this.closedByUser = true
    if (this.timer) clearTimeout(this.timer)
    try {
      this.ws?.close()
    } catch {}
  }
}
