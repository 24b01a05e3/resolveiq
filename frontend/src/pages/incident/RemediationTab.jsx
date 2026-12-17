import { CircleCheck, CircleX, HeartPulse, Play, ShieldCheck, ThumbsDown, ThumbsUp, UserCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, errorMessage } from '../../api/client'
import { ActionBadge, Badge, Button, Card, Empty, ErrorState, ValidationBadge } from '../../components/ui'
import { fmtDate } from '../../lib/useApi'

const APPROVABLE = ['VALIDATED', 'HUMAN_REVIEW_REQUIRED']
const input = 'rounded-lg border border-line bg-surface-0 px-3 py-2 text-sm outline-none focus:border-accent'

function useApprover() {
  const [name, setName] = useState(() => localStorage.getItem('resolveiq.approver') || '')
  useEffect(() => { localStorage.setItem('resolveiq.approver', name) }, [name])
  return [name, setName]
}

function MetricsCompare({ pre, post }) {
  const keys = Object.keys(pre || {})
  if (!keys.length) return null
  return (
    <table className="w-full text-xs">
      <thead className="text-[11px] uppercase tracking-wider text-ink-3">
        <tr className="border-b border-line"><th className="py-1.5 text-left">Metric (simulated)</th><th className="py-1.5 text-right">Before</th><th className="py-1.5 text-right">After</th></tr>
      </thead>
      <tbody>
        {keys.map((k) => {
          const changed = post && post[k] !== pre[k]
          return (
            <tr key={k} className="border-b border-line/50">
              <td className="py-1.5 font-mono text-ink-2">{k}</td>
              <td className="py-1.5 text-right tabular-nums">{pre[k]}</td>
              <td className={`py-1.5 text-right tabular-nums ${changed ? 'text-[#4cd46a]' : 'text-ink-2'}`}>{post ? post[k] : '-'}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function ExecutionLog({ log, animate }) {
  const [shown, setShown] = useState(animate ? 1 : log.length)
  useEffect(() => {
    if (!animate) { setShown(log.length); return undefined }
    setShown(1)
    const t = setInterval(() => setShown((n) => (n >= log.length ? n : n + 1)), 450)
    return () => clearInterval(t)
  }, [log, animate])
  return (
    <ol className="space-y-1.5" aria-label="Execution progress">
      {log.slice(0, shown).map((e, i) => (
        <li key={i} className="flex items-start gap-2 text-xs">
          <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${e.event === 'VERIFIED' ? 'bg-good' : e.event === 'REJECTED' ? 'bg-ink-3' : 'bg-accent'}`} aria-hidden />
          <span className="w-20 shrink-0 font-mono text-ink-3">{e.event}</span>
          <span className="text-ink-2">{e.detail || (e.by ? `by ${e.by}${e.comment ? ` - ${e.comment}` : ''}${e.reason ? ` - ${e.reason}` : ''}` : '')}</span>
        </li>
      ))}
      {shown < log.length && <li className="text-xs text-ink-3" role="status">Running simulation…</li>}
    </ol>
  )
}

function ActionPanel({ rec, onChange }) {
  const a = rec.remediation
  const [busy, setBusy] = useState(null)
  const [err, setErr] = useState(null)
  const [animate, setAnimate] = useState(false)
  async function run(kind) {
    setBusy(kind); setErr(null)
    try {
      if (kind === 'execute') { await api.execute(a.id); setAnimate(true) } else await api.verify(a.id)
      await onChange()
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(null) }
  }
  const v = a.verification
  return (
    <div className="mt-4 grid gap-5 border-t border-line pt-4 lg:grid-cols-2">
      <div>
        <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
          <ActionBadge status={a.status} />
          {a.approved_by && <span className="flex items-center gap-1 text-xs text-ink-2"><UserCheck size={12} aria-hidden />{a.status === 'REJECTED' ? 'Rejected' : 'Approved'} by <strong>{a.approved_by}</strong> · {fmtDate(a.approved_at)}</span>}
        </div>
        <ExecutionLog log={a.execution_log || []} animate={animate} />
        {err && <div className="mt-3"><ErrorState message={err} /></div>}
        <div className="mt-4 flex gap-2">
          {a.status === 'APPROVED' && <Button icon={Play} loading={busy === 'execute'} onClick={() => run('execute')}>Execute simulation</Button>}
          {a.status === 'EXECUTED' && <Button icon={HeartPulse} loading={busy === 'verify'} onClick={() => run('verify')}>Verify health</Button>}
        </div>
      </div>
      <div className="space-y-4">
        <MetricsCompare pre={a.pre_metrics && Object.keys(a.pre_metrics).length ? a.pre_metrics : null} post={a.executed_at ? a.post_metrics : null} />
        {v && v.checked_at && (
          <div className={`rounded-lg border p-3 text-sm ${v.healthy ? 'border-good/40 bg-good/5' : 'border-critical/40 bg-critical/5'}`}>
            <div className="flex items-center gap-2 font-medium">
              {v.healthy ? <CircleCheck size={16} className="text-good" aria-hidden /> : <CircleX size={16} className="text-critical" aria-hidden />}
              {v.healthy ? 'Health checks passing: simulated recovery verified' : 'Health checks failing: simulated recovery not verified'}
            </div>
            {v.failing_checks?.length > 0 && <ul className="mt-2 list-inside list-disc text-xs text-ink-2">{v.failing_checks.map((c) => <li key={c}>{c}</li>)}</ul>}
          </div>
        )}
      </div>
    </div>
  )
}

function DecisionForm({ rec, incidentId, approver, onChange }) {
  const [mode, setMode] = useState(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  async function decide() {
    if (approver.trim().length < 2) { setErr('Enter your name as the approving engineer first.'); return }
    if (mode === 'reject' && text.trim().length < 3) { setErr('A rejection reason is required.'); return }
    setBusy(true); setErr(null)
    try {
      if (mode === 'approve') await api.approve(incidentId, rec.recommendation_id, approver.trim(), text || null)
      else await api.reject(incidentId, rec.recommendation_id, approver.trim(), text.trim())
      await onChange()
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <div className="mt-4 border-t border-line pt-4">
      {!mode ? (
        <div className="flex gap-2">
          <Button variant="good" icon={ThumbsUp} onClick={() => setMode('approve')}>Approve</Button>
          <Button variant="danger" icon={ThumbsDown} onClick={() => setMode('reject')}>Reject</Button>
        </div>
      ) : (
        <div className="space-y-2">
          <input className={`${input} w-full`} value={text} onChange={(e) => setText(e.target.value)}
            placeholder={mode === 'approve' ? 'Optional comment' : 'Reason for rejection (required)'} aria-label={mode === 'approve' ? 'Approval comment' : 'Rejection reason'} />
          <div className="flex gap-2">
            <Button variant={mode === 'approve' ? 'good' : 'danger'} loading={busy} onClick={decide}>
              {mode === 'approve' ? 'Confirm approval' : 'Confirm rejection'}
            </Button>
            <Button variant="ghost" onClick={() => { setMode(null); setErr(null) }}>Cancel</Button>
          </div>
        </div>
      )}
      {err && <div className="mt-2 text-xs text-[#f08a8b]" role="alert">{err}</div>}
    </div>
  )
}

export default function RemediationTab({ report, onChange }) {
  const [approver, setApprover] = useApprover()
  const inc = report.incident
  const recs = report.recommendations.filter((r) => r.kind !== 'escalation')
  const canDecide = ['AWAITING_APPROVAL', 'FAILED'].includes(inc.status)
  if (!recs.length) return <Card><Empty icon={ShieldCheck} title="No recommendations to act on" /></Card>
  return (
    <div className="space-y-6">
      <Card title="Approving engineer" icon={UserCheck}>
        <div className="flex flex-wrap items-center gap-3">
          <input className={`${input} w-72`} value={approver} onChange={(e) => setApprover(e.target.value)} placeholder="e.g. alice.sre" aria-label="Approving engineer" />
          <span className="text-xs text-ink-3">Your name and the time are recorded with every decision. The MVP has no login, so this name is not verified.</span>
        </div>
      </Card>
      {recs.map((r) => {
        const approvable = APPROVABLE.includes(r.status)
        return (
          <Card key={r.db_id}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold">#{r.rank} {r.title}</span>
                  <ValidationBadge outcome={r.status} />
                  <Badge tone={{ Low: 'good', Medium: 'warning', High: 'critical' }[r.risk_level]}>Risk: {r.risk_level}</Badge>
                </div>
                <div className="mt-1 text-xs text-ink-2">{r.expected_benefit}</div>
                <div className="mt-1 text-xs text-ink-3">Simulated action <span className="font-mono">{r.action_key}</span> · rollback: {r.rollback}</div>
              </div>
              <div className="text-right text-xs text-ink-3">score <span className="font-mono text-ink-1">{r.score.toFixed(3)}</span></div>
            </div>
            {r.remediation ? <ActionPanel rec={r} onChange={onChange} />
              : approvable && canDecide ? <DecisionForm rec={r} incidentId={inc.id} approver={approver} onChange={onChange} />
                : <div className="mt-3 text-xs text-ink-3">{approvable ? `No decision possible while the incident is ${inc.status}.` : 'This recommendation did not pass validation, so it cannot be approved.'}</div>}
          </Card>
        )
      })}
    </div>
  )
}
