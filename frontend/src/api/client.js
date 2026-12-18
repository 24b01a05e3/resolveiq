// All backend calls live here, so UI components never build URLs themselves.
// Endpoints mirror backend/app/api/routers/*.py.
import axios from 'axios'

export const http = axios.create({ baseURL: '/api', timeout: 30000 })

export function errorMessage(err) {
  const detail = err?.response?.data?.detail
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.slice(1).join('.')}: ${d.msg}`).join('; ')
  return detail || err?.message || 'Request failed'
}

// Calls that go through Hindsight (retain / recall / reflect) use an LLM and can take minutes.
const SLOW = { timeout: 300000 }

const get = (url, params) => http.get(url, { params }).then((r) => r.data)
const post = (url, body, config) => http.post(url, body, config).then((r) => r.data)

export const api = {
  // system & dashboard
  health: () => get('/health'),
  overview: () => get('/dashboard/overview'),
  impact: () => get('/dashboard/impact'),
  categories: () => get('/dashboard/categories'),
  serviceHealth: () => get('/dashboard/service-health'),

  // incidents
  listIncidents: () => get('/incidents'),
  getIncident: (id) => get(`/incidents/${id}`),
  incidentHistory: (id) => get(`/incidents/${id}/history`),
  createIncident: (body) => post('/incidents', body),
  uploadLog: (id, file) => {
    const form = new FormData()
    form.append('file', file)
    return post(`/incidents/${id}/logs`, form)
  },
  submitMetrics: (id, metrics) => post(`/incidents/${id}/metrics`, metrics),
  analyze: (id) => post(`/incidents/${id}/analyze`, null, SLOW),
  demoScenarios: () => get('/incidents/demo-scenarios'),
  createDemo: (scenario, faultInjection) =>
    post(`/incidents/demo/${scenario}`, null, { params: { fault_injection: faultInjection }, ...SLOW }),

  // recommendations & validation
  recommendations: (id, allAttempts = false) => get(`/incidents/${id}/recommendations`, { all_attempts: allAttempts }),
  validation: (id) => get(`/incidents/${id}/validation`),

  // simulated remediation
  approve: (id, recommendationId, approver, comment) =>
    post(`/incidents/${id}/remediation/approve`, { recommendation_id: recommendationId, approver, comment }),
  reject: (id, recommendationId, approver, reason) =>
    post(`/incidents/${id}/remediation/reject`, { recommendation_id: recommendationId, approver, reason }),
  execute: (actionId) => post(`/remediation/${actionId}/execute`),
  verify: (actionId) => post(`/remediation/${actionId}/verify`),

  // post-mortem
  submitPostmortem: (id, body) => post(`/incidents/${id}/postmortem`, body, SLOW),

  // memory
  similar: (id) => http.get(`/memory/similar/${id}`, { timeout: 120000 }).then((r) => r.data),
  resolutions: (includeInactive = false) => get('/memory/resolutions', { include_inactive: includeInactive }),
  resolutionHistory: (rid) => get(`/memory/resolutions/${rid}/history`),
  memoryStats: () => get('/memory/stats'),
  correctMemory: (rid, body) => http.patch(`/memory/resolutions/${rid}`, body, SLOW).then((r) => r.data),
  rebuildMemory: () => post('/memory/rebuild', null, { timeout: 900000 }),

  // agents
  agentExecutions: (limit = 100) => get('/agents/executions', { limit }),
  provider: () => get('/agents/provider'),
}
