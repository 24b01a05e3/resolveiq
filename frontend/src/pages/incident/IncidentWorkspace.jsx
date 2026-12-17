import {
  Bot, Brain, ChevronRight, ClipboardCheck, FileText, Lightbulb, RefreshCw, ShieldCheck, Wrench, X,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../api/client'
import {
  Badge, Button, ErrorState, Loading, SeverityBadge, SimulationNotice, StateBadge,
} from '../../components/ui'
import { WORKFLOW } from '../../lib/labels'
import { fmtDate, useApi } from '../../lib/useApi'
import AgentsTab from './AgentsTab'
import AnalysisTab from './AnalysisTab'
import { EvidenceContext } from './evidence'
import MemoryTab from './MemoryTab'
import PostmortemTab from './PostmortemTab'
import RecommendationsTab from './RecommendationsTab'
import RemediationTab from './RemediationTab'
import ValidationTab from './ValidationTab'

const TABS = [
  { key: 'analysis', label: 'Analysis', icon: FileText },
  { key: 'agents', label: 'Agent activity', icon: Bot },
  { key: 'memory', label: 'Historical memory', icon: Brain },
  { key: 'recommendations', label: 'Recommendations', icon: Lightbulb },
  { key: 'validation', label: 'Validation', icon: ShieldCheck },
  { key: 'remediation', label: 'Remediation', icon: Wrench },
  { key: 'postmortem', label: 'Post-mortem', icon: ClipboardCheck },
]

function WorkflowStepper({ state }) {
  const terminalBad = state === 'ESCALATED' || state === 'FAILED'
  const idx = WORKFLOW.indexOf(state)
  return (
    <ol className="flex flex-wrap items-center gap-1 text-[11px]" aria-label="Workflow progress">
      {WORKFLOW.map((s, i) => {
        const done = idx > i || state === 'RESOLVED'
        const current = s === state
        return (
          <li key={s} className="flex items-center gap-1">
            <span className={`rounded-md px-2 py-1 font-medium ${current ? 'bg-accent/20 text-[#7db6f5] ring-1 ring-accent/50'
              : done ? 'bg-surface-2 text-ink-2' : 'text-ink-3'}`} aria-current={current ? 'step' : undefined}>
              {s.replaceAll('_', ' ')}
            </span>
            {i < WORKFLOW.length - 1 && <ChevronRight size={12} className="text-ink-3" aria-hidden />}
          </li>
        )
      })}
      {terminalBad && <li className="ml-2"><StateBadge state={state} /></li>}
    </ol>
  )
}

function EvidenceModal({ ev, onClose }) {
  if (!ev) return null
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" onClick={onClose} role="dialog" aria-modal="true" aria-label={`Evidence ${ev.evidence_ref}`}>
      <div className="w-full max-w-2xl rounded-xl border border-line bg-surface-1 p-5" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="font-mono text-sm text-[#7db6f5]">{ev.evidence_ref}</span>
            <Badge icon={null}>{ev.kind}</Badge>
            {ev.level && <Badge icon={null}>{ev.level}</Badge>}
            {ev.suspicious && <Badge tone="critical">Quarantined: instruction-like content, never followed</Badge>}
          </div>
          <button onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <pre className="whitespace-pre-wrap break-words rounded-lg bg-surface-0 p-3 font-mono text-xs text-ink-1">{ev.content}</pre>
        <div className="mt-3 grid grid-cols-3 gap-3 text-xs text-ink-2">
          <div>Timestamp: {ev.timestamp || '-'}</div><div>Service: {ev.service || '-'}</div>
          <div>{ev.metric_name ? `Metric: ${ev.metric_name}` : ''}</div>
        </div>
      </div>
    </div>
  )
}

export default function IncidentWorkspace() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'analysis'
  const [openRef, setOpenRef] = useState(null)

  const { data, error, loading, reload } = useApi(async () => {
    const [report, history] = await Promise.all([api.getIncident(id), api.incidentHistory(id)])
    let memory = null
    if (report.analysis) memory = await api.similar(id).catch(() => null)
    return { report, history, memory }
  }, [id])

  const byRef = useMemo(() => Object.fromEntries((data?.report.evidence || []).map((e) => [e.evidence_ref, e])), [data])
  const ctx = useMemo(() => ({ byRef, open: setOpenRef }), [byRef])

  if (loading && !data) return <Loading label="Loading incident…" />
  if (error && !data) return <ErrorState message={error} onRetry={reload} />
  const { report, history, memory } = data
  const inc = report.incident
  const refresh = () => reload({ silent: true })

  const pendingApproval = report.recommendations.filter((r) => ['VALIDATED', 'HUMAN_REVIEW_REQUIRED'].includes(r.status) && r.kind !== 'escalation' && !r.remediation).length

  const body = {
    analysis: <AnalysisTab report={report} />,
    agents: <AgentsTab history={history} report={report} />,
    memory: <MemoryTab memory={memory} analyzed={!!report.analysis} />,
    recommendations: <RecommendationsTab incidentId={inc.id} current={report.recommendations} />,
    validation: <ValidationTab reports={history.validation_reports} analysis={report.analysis} />,
    remediation: <RemediationTab report={report} onChange={refresh} />,
    postmortem: <PostmortemTab report={report} onChange={refresh} />,
  }[tab]

  return (
    <EvidenceContext.Provider value={ctx}>
      <div className="mb-1 text-xs text-ink-3"><Link to="/incidents" className="hover:text-ink-1">Incidents</Link> / {inc.reference}</div>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight">
            <span className="font-mono text-lg text-[#7db6f5]">{inc.reference}</span> {inc.title}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-ink-2">
            <StateBadge state={inc.status} /> <SeverityBadge severity={inc.severity} />
            {inc.category && <Badge icon={null}>{inc.category}</Badge>}
            <span>{inc.service} · {inc.environment}</span>
            <span className="text-ink-3">· created {fmtDate(inc.created_at)}</span>
            {inc.is_simulated && <Badge icon={null}>simulated data</Badge>}
            {inc.demo_fault_injection && <Badge tone="warning">demo fault injection</Badge>}
          </div>
        </div>
        <Button variant="secondary" icon={RefreshCw} onClick={refresh}>Refresh</Button>
      </div>

      <div className="mb-4 rounded-xl border border-line bg-surface-1 p-3"><WorkflowStepper state={inc.status} /></div>
      {inc.status === 'AWAITING_APPROVAL' && pendingApproval > 0 && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-warning/30 bg-warning/5 px-4 py-3 text-sm">
          <span className="text-warning">{pendingApproval} validated recommendation(s) are waiting for an engineer's decision.</span>
          <Button variant="secondary" icon={Wrench} onClick={() => setParams({ tab: 'remediation' })}>Review and approve</Button>
        </div>
      )}
      {inc.status === 'ESCALATED' && (
        <div className="mb-4"><ErrorState message={history.workflow.transitions.at(-1)?.reason || 'Escalated to a human engineer.'} /></div>
      )}

      <div className="mb-5 flex gap-1 overflow-x-auto border-b border-line" role="tablist">
        {TABS.map(({ key, label, icon: Icon }) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setParams({ tab: key })}
            className={`-mb-px flex items-center gap-2 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm ${tab === key
              ? 'border-accent text-ink-1' : 'border-transparent text-ink-2 hover:text-ink-1'}`}>
            <Icon size={15} aria-hidden /> {label}
          </button>
        ))}
      </div>
      {['remediation'].includes(tab) && <div className="mb-4"><SimulationNotice /></div>}
      {body}
      <EvidenceModal ev={openRef ? byRef[openRef] || { evidence_ref: openRef, kind: 'missing', content: 'This evidence ID does not exist in the incident. It was cited without support.', suspicious: true } : null} onClose={() => setOpenRef(null)} />
    </EvidenceContext.Provider>
  )
}
