import { ArrowRight, Bot, CircleCheck, CircleX, GitBranch, Workflow } from 'lucide-react'
import { Badge, Card, Empty, ValidationBadge } from '../../components/ui'
import { AGENT_LABEL } from '../../lib/labels'
import { fmtDate } from '../../lib/useApi'

const ORDER = ['incident_analysis', 'memory_learning', 'solution_recommendation', 'validation_safety']

export default function AgentsTab({ history }) {
  const runs = history.agents
  const lastValidation = history.validation_reports.at(-1)
  return (
    <div className="space-y-6">
      <Card title="Orchestrator pipeline" icon={Workflow}>
        <p className="mb-4 text-xs text-ink-3">
          The orchestrator is deterministic code, not an AI agent. It calls each agent in turn, passes typed data between them,
          and allows Agent 4 to send at most two correction requests back to Agent 3.
        </p>
        <div className="grid gap-3 lg:grid-cols-4">
          {ORDER.map((name, i) => {
            const mine = runs.filter((r) => r.agent === name)
            const last = mine.at(-1)
            return (
              <div key={name} className="relative rounded-lg border border-line bg-surface-0 p-4">
                {i < 3 && <ArrowRight size={16} className="absolute -right-3 top-1/2 z-10 hidden -translate-y-1/2 text-ink-3 lg:block" aria-hidden />}
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2 text-sm font-medium"><Bot size={15} aria-hidden />{AGENT_LABEL[name]}</span>
                </div>
                {!last ? <div className="mt-3 text-xs text-ink-3">Not run</div> : (
                  <>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <Badge tone={last.status === 'SUCCESS' ? 'good' : 'critical'}>{last.status}</Badge>
                      <span className="font-mono text-xs text-ink-2">{last.duration_ms} ms</span>
                      {mine.length > 1 && <Badge tone="info" icon={null}>{mine.length} runs</Badge>}
                      {name === 'validation_safety' && lastValidation && <ValidationBadge outcome={lastValidation.outcome} />}
                    </div>
                    <div className="mt-3 text-[11px] uppercase tracking-wider text-ink-3">Task</div>
                    <div className="text-xs text-ink-2">{last.task}</div>
                    <div className="mt-2 text-[11px] uppercase tracking-wider text-ink-3">Input</div>
                    <div className="break-words text-xs text-ink-2">{last.input_summary}</div>
                    <div className="mt-2 text-[11px] uppercase tracking-wider text-ink-3">Output</div>
                    <div className="break-words text-xs text-ink-1">{last.output_summary || '-'}</div>
                    {last.error && <div className="mt-2 rounded bg-critical/10 p-2 text-xs text-[#f08a8b]">{last.error}</div>}
                  </>
                )}
              </div>
            )
          })}
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Execution log" icon={Bot} bodyClass="p-2">
          {runs.length ? (
            <ol className="divide-y divide-line/60">
              {runs.map((r, i) => (
                <li key={i} className="flex items-start gap-3 px-3 py-2.5 text-sm">
                  {r.status === 'SUCCESS' ? <CircleCheck size={16} className="mt-0.5 text-good" aria-label="success" />
                    : <CircleX size={16} className="mt-0.5 text-critical" aria-label="failed" />}
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{AGENT_LABEL[r.agent] || r.agent}</span>
                      <span className="font-mono text-xs text-ink-3">{r.duration_ms} ms · {r.llm_provider}</span>
                    </div>
                    <div className="truncate text-xs text-ink-2" title={r.output_summary}>{r.output_summary || r.error}</div>
                  </div>
                  <span className="whitespace-nowrap text-[11px] text-ink-3">{fmtDate(r.at)}</span>
                </li>
              ))}
            </ol>
          ) : <Empty title="No agent executions yet" />}
        </Card>
        <Card title="Workflow transitions (audit)" icon={GitBranch} bodyClass="p-2">
          {history.workflow.transitions.length ? (
            <ol className="divide-y divide-line/60">
              {history.workflow.transitions.map((t, i) => (
                <li key={i} className="px-3 py-2.5 text-sm">
                  <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                    <span className="text-ink-3">{t.from}</span><ArrowRight size={12} aria-hidden /><span className="text-ink-1">{t.to}</span>
                    <span className="ml-auto text-[11px] text-ink-3">{fmtDate(t.at)}</span>
                  </div>
                  {t.reason && <div className="mt-0.5 text-xs text-ink-2">{t.reason}</div>}
                </li>
              ))}
            </ol>
          ) : <Empty title="No transitions yet" />}
        </Card>
      </div>
    </div>
  )
}
