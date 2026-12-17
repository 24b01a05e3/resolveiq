import { FileText, Gauge, ScanSearch, ShieldAlert, Sparkles } from 'lucide-react'
import { Badge, Card, Empty, KV, SeverityBadge } from '../../components/ui'
import { Ref, Refs } from './evidence'

function ConfidenceBar({ value }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-28 rounded-full bg-surface-2"><div className="h-1.5 rounded-full bg-accent" style={{ width: `${value * 100}%` }} /></div>
      <span className="font-mono text-xs tabular-nums">{value.toFixed(2)}</span>
    </div>
  )
}

export default function AnalysisTab({ report }) {
  const a = report.analysis
  const evidence = report.evidence
  return (
    <div className="space-y-6">
      {!a ? (
        <Card><Empty icon={ScanSearch} title="Not analysed yet">This incident has not been through the agent workflow.</Empty></Card>
      ) : (
        <>
          <Card title="Agent 1 · Incident analysis" icon={ScanSearch}>
            <div className="grid gap-5 md:grid-cols-5">
              <KV label="Incident ID"><span className="font-mono">{report.incident.reference}</span></KV>
              <KV label="Category">{a.incident_type}</KV>
              <KV label="Severity"><SeverityBadge severity={a.severity} /></KV>
              <KV label="Affected services">{a.affected_services.join(', ')}</KV>
              <KV label="Overall confidence"><ConfidenceBar value={a.confidence} /></KV>
            </div>
            <p className="mt-4 text-sm text-ink-2">{a.summary}</p>
            <p className="mt-2 text-xs text-ink-3">{a.confidence_explanation}</p>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card title="Observed facts" icon={Gauge}>
              {a.observations.length ? (
                <ul className="space-y-3">
                  {a.observations.map((o, i) => (
                    <li key={i} className="text-sm">
                      <div className="flex items-start gap-2"><Badge tone="info" icon={null}>FACT</Badge><span>{o.claim}</span></div>
                      <div className="mt-1 pl-12"><Refs ids={o.evidence_refs} /></div>
                    </li>
                  ))}
                </ul>
              ) : <Empty title="No abnormal facts extracted" />}
              {a.abnormal_patterns.length > 0 && (
                <div className="mt-5 border-t border-line pt-4">
                  <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-ink-3">Abnormal patterns</div>
                  <ul className="list-inside list-disc space-y-1 text-sm text-ink-2">{a.abnormal_patterns.map((p) => <li key={p}>{p}</li>)}</ul>
                </div>
              )}
            </Card>

            <Card title="Possible root causes (hypotheses)" icon={Sparkles}>
              {a.possible_root_causes.length ? (
                <ul className="space-y-4">
                  {a.possible_root_causes.map((h) => (
                    <li key={h.cause_key} className="rounded-lg border border-line bg-surface-0 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium">{h.cause}</span>
                        <span className="flex items-center gap-2">
                          <Badge tone="warning" icon={null}>{h.status}</Badge>
                          {h.source === 'llm' && <Badge tone="info" icon={null}>LLM-suggested</Badge>}
                          <ConfidenceBar value={h.confidence} />
                        </span>
                      </div>
                      <p className="mt-2 text-xs text-ink-2">{h.explanation}</p>
                      <div className="mt-2 flex items-center gap-2 text-xs text-ink-3">Evidence: <Refs ids={h.evidence_refs} /></div>
                    </li>
                  ))}
                </ul>
              ) : <Empty title="No hypothesis matched">The evidence did not match a known failure signature. Diagnostics are recommended.</Empty>}
            </Card>
          </div>

          {a.suspicious_content_refs.length > 0 && (
            <div className="flex items-start gap-3 rounded-xl border border-critical/40 bg-critical/5 p-4 text-sm">
              <ShieldAlert size={18} className="mt-0.5 shrink-0 text-critical" aria-hidden />
              <div>
                <div className="font-medium text-[#f08a8b]">Prompt-injection attempt quarantined</div>
                <div className="mt-1 text-ink-2">These entries contain instruction-like text. They were excluded from analysis and never followed: <Refs ids={a.suspicious_content_refs} /></div>
              </div>
            </div>
          )}
        </>
      )}

      <Card title={`Supporting evidence (${evidence.length})`} icon={FileText} bodyClass="p-2">
        <div className="max-h-[420px] overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-surface-1 text-[11px] uppercase tracking-wider text-ink-3">
              <tr className="border-b border-line"><th className="px-3 py-2">Ref</th><th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Level</th><th className="px-3 py-2">Service</th><th className="px-3 py-2">Content</th></tr>
            </thead>
            <tbody>
              {evidence.map((e) => (
                <tr key={e.evidence_ref} className={`border-b border-line/50 ${e.suspicious ? 'bg-critical/5' : ''}`}>
                  <td className="px-3 py-1.5"><Ref id={e.evidence_ref} /></td>
                  <td className="px-3 py-1.5 text-ink-2">{e.kind}</td>
                  <td className="px-3 py-1.5 text-ink-2">{e.level || '-'}</td>
                  <td className="px-3 py-1.5 text-ink-2">{e.service || '-'}</td>
                  <td className="max-w-[640px] truncate px-3 py-1.5 font-mono text-ink-1" title={e.content}>{e.content}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}
