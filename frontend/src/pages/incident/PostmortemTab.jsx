import { ArrowRight, Brain, ClipboardCheck, Repeat, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorMessage } from '../../api/client'
import { Badge, Button, Card, Empty, ErrorState, KV, OutcomeBadge } from '../../components/ui'
import { ACTION_KEYS, ROOT_CAUSES } from '../../lib/labels'

const CLOSED = ['RESOLVED', 'FAILED', 'ESCALATED']
const input = 'w-full rounded-lg border border-line bg-surface-0 px-3 py-2 text-sm outline-none focus:border-accent'

function defaults(report) {
  const top = report.analysis?.possible_root_causes?.[0]
  const acted = report.recommendations.find((r) => r.remediation && r.remediation.status?.startsWith('VERIFIED'))
  return {
    actual_root_cause_key: top?.cause_key in ROOT_CAUSES ? top.cause_key : 'db_connection_pool_exhaustion',
    actual_resolution: acted?.title || '',
    action_key: acted?.action_key || 'increase_db_pool',
    success: acted ? acted.remediation.status === 'VERIFIED_SUCCESS' : true,
    recovery_time_minutes: 15,
    feedback: '',
    submitted_by: localStorage.getItem('resolveiq.approver') || '',
  }
}

function score(v) { return v == null ? 'no history' : `${v >= 0 ? '+' : ''}${v.toFixed(2)}` }

function LearningEffect({ result }) {
  const le = result.learning_effect
  return (
    <Card title="Memory learning effect" icon={Brain}>
      <div className="flex flex-wrap items-center gap-3">
        <OutcomeBadge outcome={result.memory_outcome_status} />
        <span className="text-sm text-ink-2">stored as <span className="font-mono">{result.incident_ref}</span> · vector indexed: {result.vector_indexed ? 'yes' : 'no (SQLite only)'}</span>
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-4">
        <div className="rounded-lg border border-line bg-surface-0 px-4 py-3">
          <div className="text-[11px] uppercase tracking-wider text-ink-3">Outcome score before</div>
          <div className="text-2xl font-semibold tabular-nums">{score(le.outcome_score_before)}</div>
        </div>
        <ArrowRight className="text-ink-3" aria-hidden />
        <div className="rounded-lg border border-accent/50 bg-accent/10 px-4 py-3">
          <div className="text-[11px] uppercase tracking-wider text-ink-3">Outcome score after</div>
          <div className="text-2xl font-semibold tabular-nums">{score(le.outcome_score_after)}</div>
        </div>
        <div className="text-xs text-ink-3">for action <span className="font-mono text-ink-1">{le.action_key}</span></div>
      </div>
      <p className="mt-4 flex items-start gap-2 text-sm text-ink-2"><TrendingUp size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden />{le.explanation}</p>
      <ul className="mt-3 list-inside list-disc text-xs text-ink-3">{result.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </Card>
  )
}

export default function PostmortemTab({ report, onChange }) {
  const navigate = useNavigate()
  const inc = report.incident
  const [form, setForm] = useState(() => defaults(report))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [result, setResult] = useState(null)
  const [recurring, setRecurring] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function submit(e) {
    e.preventDefault()
    if (form.submitted_by.trim().length < 2 || form.actual_resolution.trim().length < 3) {
      setErr('Engineer name and actual resolution are required.'); return
    }
    setBusy(true); setErr(null)
    try {
      const out = await api.submitPostmortem(inc.id, {
        ...form, actual_root_cause: ROOT_CAUSES[form.actual_root_cause_key],
        recovery_time_minutes: Number(form.recovery_time_minutes),
      })
      setResult(out)
      await onChange()
    } catch (e2) { setErr(errorMessage(e2)) } finally { setBusy(false) }
  }

  // Re-submit the same evidence as a new incident to show how memory changes the ranking.
  async function recurrence() {
    setRecurring(true); setErr(null)
    try {
      const pre = report.recommendations.find((r) => r.remediation?.pre_metrics && Object.keys(r.remediation.pre_metrics).length)?.remediation.pre_metrics
      const logs = report.evidence.filter((e) => e.kind === 'log').map((e) => e.content).join('\n')
      const created = await api.createIncident({
        title: `${inc.title} (recurrence)`, description: inc.description, service: inc.service,
        environment: inc.environment, logs: logs || null, metrics: pre || inc.metrics || null,
      })
      await api.analyze(created.incident.id)
      navigate(`/incidents/${created.incident.id}?tab=recommendations`)
    } catch (e) { setErr(errorMessage(e)) } finally { setRecurring(false) }
  }

  const pm = report.postmortem
  return (
    <div className="space-y-6">
      {err && <ErrorState message={err} />}
      {result && <LearningEffect result={result} />}
      {pm ? (
        <Card title="Submitted post-mortem" icon={ClipboardCheck}
          action={<Button variant="secondary" icon={Repeat} loading={recurring} onClick={recurrence}>Simulate a recurrence</Button>}>
          <div className="grid gap-5 md:grid-cols-3">
            <KV label="Actual root cause">{pm.actual_root_cause}</KV>
            <KV label="Action taken"><span className="font-mono">{pm.action_key}</span></KV>
            <KV label="Result">{pm.success ? <Badge tone="good">Success</Badge> : <Badge tone="critical">Failed</Badge>}</KV>
            <KV label="Recovery time">{pm.recovery_time_minutes} min</KV>
            <KV label="Stored in memory as"><OutcomeBadge outcome={pm.memory_outcome_status} /></KV>
            <KV label="Submitted by">{pm.submitted_by}</KV>
          </div>
          <p className="mt-4 text-xs text-ink-3">"Simulate a recurrence" files a new incident with the same evidence. Its Recommendations tab will cite {inc.reference} and show how this outcome changed the ranking.</p>
        </Card>
      ) : !CLOSED.includes(inc.status) ? (
        <Card><Empty icon={ClipboardCheck} title="Post-mortem opens once the incident is closed">
          The incident is {inc.status}. Resolve it (or let it fail or escalate) first. Memory is only updated from closed, verified outcomes.
        </Empty></Card>
      ) : (
        <Card title="Post-mortem" icon={ClipboardCheck}>
          <form onSubmit={submit} className="grid gap-4 md:grid-cols-2" noValidate>
            <label className="block"><span className="mb-1 block text-xs text-ink-2">Actual root cause</span>
              <select className={input} value={form.actual_root_cause_key} onChange={set('actual_root_cause_key')}>
                {Object.entries(ROOT_CAUSES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select></label>
            <label className="block"><span className="mb-1 block text-xs text-ink-2">Action taken</span>
              <select className={input} value={form.action_key} onChange={set('action_key')}>
                {ACTION_KEYS.map((k) => <option key={k}>{k}</option>)}
              </select></label>
            <label className="block md:col-span-2"><span className="mb-1 block text-xs text-ink-2">Actual resolution</span>
              <input className={input} value={form.actual_resolution} onChange={set('actual_resolution')} /></label>
            <label className="block"><span className="mb-1 block text-xs text-ink-2">Recovery time (minutes)</span>
              <input type="number" min="0" className={input} value={form.recovery_time_minutes} onChange={set('recovery_time_minutes')} /></label>
            <label className="block"><span className="mb-1 block text-xs text-ink-2">Engineer</span>
              <input className={input} value={form.submitted_by} onChange={set('submitted_by')} placeholder="alice.sre" /></label>
            <label className="flex items-center gap-2 text-sm text-ink-2 md:col-span-2">
              <input type="checkbox" checked={form.success} onChange={set('success')} /> The resolution succeeded
            </label>
            <label className="block md:col-span-2"><span className="mb-1 block text-xs text-ink-2">Engineer feedback</span>
              <textarea className={`${input} h-20`} value={form.feedback} onChange={set('feedback')} /></label>
            <div className="md:col-span-2">
              <Button type="submit" icon={ClipboardCheck} loading={busy}>Submit post-mortem and update memory</Button>
              <p className="mt-2 text-xs text-ink-3">If your result contradicts the simulated health verification, the record is stored as UNVERIFIED and does not affect future rankings.</p>
            </div>
          </form>
        </Card>
      )}
    </div>
  )
}
