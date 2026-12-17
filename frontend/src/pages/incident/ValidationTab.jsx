import { CircleCheck, CircleX, ShieldCheck, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { Badge, Card, Empty, ValidationBadge } from '../../components/ui'
import { Refs } from './evidence'

function Findings({ findings, onlyFailed }) {
  const rows = onlyFailed ? findings.filter((f) => !f.passed) : findings
  if (!rows.length) return <div className="text-xs text-ink-3">All checks passed.</div>
  return (
    <ul className="space-y-1.5">
      {rows.map((f, i) => (
        <li key={i} className="flex items-start gap-2 text-xs">
          {f.passed ? <CircleCheck size={14} className="mt-0.5 shrink-0 text-good" aria-label="passed" />
            : f.severity === 'blocking' ? <CircleX size={14} className="mt-0.5 shrink-0 text-critical" aria-label="blocking failure" />
              : <TriangleAlert size={14} className="mt-0.5 shrink-0 text-warning" aria-label="warning" />}
          <span className="font-mono text-ink-3">{f.check}</span>
          <span className={f.passed ? 'text-ink-2' : 'text-ink-1'}>{f.message}</span>
          {f.refs?.length > 0 && <Refs ids={f.refs} />}
        </li>
      ))}
    </ul>
  )
}

function ListBlock({ title, items, tone }) {
  return (
    <div className="rounded-lg border border-line bg-surface-0 p-3">
      <div className="mb-2 flex items-center justify-between text-[11px] uppercase tracking-wider text-ink-3">
        {title} <Badge tone={items.length ? tone : 'good'}>{items.length}</Badge>
      </div>
      {items.length ? <ul className="list-inside list-disc space-y-1 text-xs text-ink-2">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
        : <div className="text-xs text-ink-3">None</div>}
    </div>
  )
}

export default function ValidationTab({ reports }) {
  const [sel, setSel] = useState(reports.length - 1)
  const [onlyFailed, setOnlyFailed] = useState(false)
  if (!reports.length) return <Card><Empty icon={ShieldCheck} title="No validation report yet" /></Card>
  const r = reports[Math.min(sel, reports.length - 1)]
  const supported = r.per_recommendation.flatMap((v) => v.supported_claims)
  return (
    <div className="space-y-6">
      <Card title="Agent 4 · Validation and correction attempts" icon={ShieldCheck}>
        <ol className="flex flex-wrap items-center gap-2" aria-label="Validation attempts">
          {reports.map((x, i) => (
            <li key={i}>
              <button onClick={() => setSel(i)} className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${i === sel ? 'border-accent bg-accent/10' : 'border-line hover:border-ink-3'}`}>
                {i === 0 ? 'Initial validation' : `Correction ${i}`} <ValidationBadge outcome={x.outcome} />
              </button>
            </li>
          ))}
        </ol>
        <p className="mt-3 text-xs text-ink-3">
          The deterministic checks decide the outcome. A high confidence score cannot override a failed check.
          Passing validation reduces the risk of errors; it does not guarantee their absence.
        </p>
        {r.feedback_for_recommender.length > 0 && (
          <div className="mt-4 rounded-lg border border-critical/30 bg-critical/5 p-3">
            <div className="mb-1 text-xs font-medium text-[#f08a8b]">Feedback sent to Agent 3 for correction</div>
            <ul className="list-inside list-disc space-y-0.5 text-xs text-ink-2">{r.feedback_for_recommender.map((f) => <li key={f}>{f}</li>)}</ul>
          </div>
        )}
      </Card>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <ListBlock title="Supported claims" items={supported} tone="good" />
        <ListBlock title="Unsupported claims" items={r.unsupported_claims} tone="critical" />
        <ListBlock title="Missing evidence" items={r.missing_evidence} tone="warning" />
        <ListBlock title="Contradictions" items={r.contradictions} tone="serious" />
        <ListBlock title="Safety findings" items={r.safety_findings} tone="critical" />
      </div>

      <Card title="Per-recommendation checks" icon={ShieldCheck}
        action={<label className="flex items-center gap-2 text-xs text-ink-2"><input type="checkbox" checked={onlyFailed} onChange={(e) => setOnlyFailed(e.target.checked)} /> Failed checks only</label>}>
        <div className="space-y-5">
          {r.per_recommendation.map((v) => (
            <div key={v.recommendation_id} className="rounded-lg border border-line bg-surface-0 p-4">
              <div className="mb-3 flex items-center gap-2">
                <span className="font-mono text-sm">{v.recommendation_id}</span><ValidationBadge outcome={v.outcome} />
              </div>
              <Findings findings={v.findings} onlyFailed={onlyFailed} />
            </div>
          ))}
        </div>
      </Card>

      <Card title="Analysis checks (Agent 1 output)" icon={ShieldCheck}>
        <Findings findings={r.analysis_findings} onlyFailed={onlyFailed} />
        {r.llm_review && <div className="mt-4 rounded-lg bg-surface-0 p-3 text-xs text-ink-2"><strong>Advisory LLM review:</strong> {r.llm_review}</div>}
      </Card>
    </div>
  )
}
