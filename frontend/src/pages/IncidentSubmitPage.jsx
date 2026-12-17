import { FileText, FlaskConical, Play, Siren, Upload, X } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../api/client'
import { Badge, Button, Card, ErrorState, Loading, PageHeader } from '../components/ui'
import { useApi } from '../lib/useApi'

const MAX_BYTES = 2_000_000
const ALLOWED = ['.txt', '.log', '.json']
const input = 'w-full rounded-lg border border-line bg-surface-0 px-3 py-2 text-sm outline-none focus:border-accent'

const EMPTY = { title: '', description: '', service: '', environment: 'production', severity: '', logs: '', metrics: '', demo_fault_injection: false }

export function validateForm(f, files) {
  const errors = {}
  if (f.title.trim().length < 3) errors.title = 'Title must be at least 3 characters.'
  if (f.description.trim().length < 10) errors.description = 'Describe the incident (at least 10 characters).'
  if (!f.service.trim()) errors.service = 'Service name is required.'
  if (f.metrics.trim()) {
    try {
      const m = JSON.parse(f.metrics)
      if (typeof m !== 'object' || m === null) errors.metrics = 'Metrics must be a JSON object or array.'
    } catch { errors.metrics = 'Metrics must be valid JSON, e.g. {"api_latency_ms": 8500}.' }
  }
  for (const file of files) {
    const ext = file.name.includes('.') ? `.${file.name.split('.').pop().toLowerCase()}` : ''
    if (!ALLOWED.includes(ext)) errors.files = `${file.name}: only .txt, .log and .json files are allowed.`
    else if (file.size > MAX_BYTES) errors.files = `${file.name}: larger than 2 MB.`
  }
  return errors
}

function Field({ label, error, children, hint }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-ink-2">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[11px] text-ink-3">{hint}</span>}
      {error && <span className="mt-1 block text-xs text-[#f08a8b]" role="alert">{error}</span>}
    </label>
  )
}

export default function IncidentSubmitPage() {
  const navigate = useNavigate()
  const scenarios = useApi(() => api.demoScenarios(), [])
  const [form, setForm] = useState(EMPTY)
  const [files, setFiles] = useState([])
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(null)
  const [submitError, setSubmitError] = useState(null)
  const [inject, setInject] = useState(true)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function submit(e) {
    e.preventDefault()
    const errs = validateForm(form, files)
    setErrors(errs)
    if (Object.keys(errs).length) return
    setSubmitError(null)
    try {
      setBusy('Creating incident…')
      const body = {
        title: form.title, description: form.description, service: form.service, environment: form.environment,
        severity: form.severity || null, logs: form.logs || null,
        metrics: form.metrics.trim() ? JSON.parse(form.metrics) : null, demo_fault_injection: form.demo_fault_injection,
      }
      const created = await api.createIncident(body)
      const id = created.incident.id
      for (const f of files) {
        setBusy(`Uploading ${f.name}…`)
        await api.uploadLog(id, f)
      }
      setBusy('Running agents: analysis → memory → recommendation → validation…')
      await api.analyze(id)
      navigate(`/incidents/${id}`)
    } catch (err) {
      setSubmitError(errorMessage(err))
    } finally {
      setBusy(null)
    }
  }

  async function runDemo(key) {
    setSubmitError(null)
    setBusy(`Running demo scenario "${key}"…`)
    try {
      const rep = await api.createDemo(key, inject)
      navigate(`/incidents/${rep.incident.id}`)
    } catch (err) {
      setSubmitError(errorMessage(err))
    } finally { setBusy(null) }
  }

  function loadScenario(s) {
    setForm({ ...EMPTY, ...s, severity: s.severity || '', metrics: JSON.stringify(s.metrics, null, 2), logs: s.logs || '' })
    setErrors({})
  }

  return (
    <>
      <PageHeader title="Report an incident" subtitle="Describe the problem and attach logs and metrics. Uploaded content is treated as untrusted data." />
      {submitError && <div className="mb-4"><ErrorState message={submitError} /></div>}
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Incident details" icon={Siren} className="xl:col-span-2">
          <form onSubmit={submit} className="space-y-4" noValidate>
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Title" error={errors.title}>
                <input className={input} value={form.title} onChange={set('title')} placeholder="Payment API degradation" />
              </Field>
              <Field label="Service" error={errors.service}>
                <input className={input} value={form.service} onChange={set('service')} placeholder="Payment API" />
              </Field>
            </div>
            <Field label="Description" error={errors.description}>
              <textarea className={`${input} h-24`} value={form.description} onChange={set('description')}
                placeholder="What is happening, since when, who is affected…" />
            </Field>
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Environment">
                <select className={input} value={form.environment} onChange={set('environment')}>
                  <option value="production">production</option><option value="staging">staging</option>
                  <option value="development">development</option>
                </select>
              </Field>
              <Field label="Reported severity" hint="Agent 1 may raise it based on evidence.">
                <select className={input} value={form.severity} onChange={set('severity')}>
                  <option value="">Let the agent decide</option>
                  {['Low', 'Medium', 'High', 'Critical'].map((s) => <option key={s}>{s}</option>)}
                </select>
              </Field>
            </div>
            <Field label="Log lines (paste)" hint="One entry per line. Timestamps, levels and [service] tags are parsed.">
              <textarea className={`${input} h-36 font-mono text-xs`} value={form.logs} onChange={set('logs')}
                placeholder="2026-12-17T09:15:12Z ERROR [payment-api] Connection pool exhausted" />
            </Field>
            <Field label="Log files" error={errors.files} hint=".txt, .log or .json · max 2 MB each">
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-line px-3 py-2 text-sm text-ink-2 hover:border-accent">
                  <Upload size={14} aria-hidden /> Choose files
                  <input type="file" multiple accept=".txt,.log,.json" className="sr-only" aria-label="Log files"
                    onChange={(e) => setFiles([...files, ...e.target.files])} />
                </label>
                {files.map((f, i) => (
                  <span key={f.name + i} className="inline-flex items-center gap-1 rounded-md bg-surface-2 px-2 py-1 text-xs">
                    <FileText size={12} aria-hidden /> {f.name}
                    <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X size={12} /></button>
                  </span>
                ))}
              </div>
            </Field>
            <Field label="Monitoring metrics (JSON)" error={errors.metrics}>
              <textarea className={`${input} h-28 font-mono text-xs`} value={form.metrics} onChange={set('metrics')}
                placeholder={'{\n  "api_latency_ms": 8500,\n  "db_connection_utilization_percent": 98\n}'} />
            </Field>
            <label className="flex items-center gap-2 text-sm text-ink-2">
              <input type="checkbox" checked={form.demo_fault_injection} onChange={set('demo_fault_injection')} />
              Demo: inject an unsupported recommendation to show validation and correction
            </label>
            <div className="flex items-center gap-3 pt-2">
              <Button type="submit" icon={Play} loading={!!busy}>Submit and analyse</Button>
              {busy && <span className="text-sm text-ink-2" role="status">{busy}</span>}
            </div>
          </form>
        </Card>

        <Card title="Demo scenarios" icon={FlaskConical}>
          <p className="mb-3 text-xs text-ink-3">Built-in simulated incidents. "Run" creates and analyses one immediately; "Load" fills the form.</p>
          <label className="mb-4 flex items-center gap-2 text-xs text-ink-2">
            <input type="checkbox" checked={inject} onChange={(e) => setInject(e.target.checked)} />
            Inject an unsupported recommendation (shows rejection and correction)
          </label>
          {scenarios.loading ? <Loading /> : scenarios.error ? <ErrorState message={scenarios.error} /> : (
            <ul className="space-y-2">
              {Object.entries(scenarios.data).map(([key, s]) => (
                <li key={key} className="rounded-lg border border-line bg-surface-0 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-medium">{s.title}</div>
                      <div className="text-xs text-ink-3">{s.service} · {s.environment}</div>
                    </div>
                    <Badge icon={null}>simulated</Badge>
                  </div>
                  <div className="mt-2 flex gap-2">
                    <Button variant="primary" className="!px-2.5 !py-1 text-xs" icon={Play} disabled={!!busy} onClick={() => runDemo(key)}>Run</Button>
                    <Button variant="secondary" className="!px-2.5 !py-1 text-xs" onClick={() => loadScenario(s)}>Load into form</Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  )
}
