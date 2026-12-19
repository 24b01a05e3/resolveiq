import { Activity, Bot, Brain, HeartPulse, ListChecks, Siren } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { CategoryBarChart, OutcomeBreakdown } from '../components/charts'
import IncidentTable from '../components/IncidentTable'
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, RefreshButton } from '../components/ui'
import { AGENT_LABEL } from '../lib/labels'
import { fmtPct, useApi } from '../lib/useApi'


export default function OverviewPage() {
  const { data, error, loading, updatedAt, reload } = useApi(async () => {
    const [overview, categories, services, memory, impact] = await Promise.all([
      api.overview(), api.categories(), api.serviceHealth(), api.memoryStats(),
      Promise.resolve().then(api.impact).catch(() => null), // optional: the rest of the dashboard still loads without it
    ])
    return { overview, categories, services, memory, impact }
  }, [])

  if (loading && !data) return <Loading label="Loading dashboard…" />
  if (error && !data) return <ErrorState message={error} onRetry={reload} />
  const { overview: o, categories, services, memory, impact } = data
  const pending = o.pending_incidents ?? (o.open_incidents + o.escalated_incidents)

  return (
    <>
      <PageHeader
        title="Operations overview"
        subtitle="Live statistics from the ResolveIQ backend. Demo data is simulated."
        actions={<>
          <RefreshButton loading={loading} updatedAt={updatedAt} error={error} onClick={reload} />
          <Link to="/incidents/new"><Button icon={Siren}>Report incident</Button></Link>
        </>}
      />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
        <OverviewCard label="Total incidents" value={o.total_incidents} sub="reported so far"
          note="Every incident ever reported" />
        <OverviewCard label="Resolved" value={o.resolved_incidents} sub="fixed and verified" tone="good"
          note="Fix applied and health checks passed" />
        <OverviewCard label="Pending" value={pending} sub="still to be resolved" tone="warning"
          note={pendingNote(o)} />
        <OverviewCard label="Critical" value={o.critical_incidents} tone="critical"
          sub={`${o.critical_pending ?? 0} still pending`} note="Highest severity: fix these first" />
        <OverviewCard label="Avg time to resolve"
          value={o.avg_resolution_minutes == null ? '-' : fmtMinutes(o.avg_resolution_minutes)}
          unit={o.avg_resolution_minutes == null ? null : 'min'}
          sub={o.avg_resolution_minutes == null ? 'nothing resolved yet' : 'from report to verified fix'}
          note="Recovery time recorded in post-mortems" />
        <OverviewCard label="Fix success rate" value={fmtPct(o.verified_success_rate)} tone="accent"
          sub={o.verified_outcomes ? `${o.verified_successes} of ${o.verified_outcomes} verified fixes worked` : 'no verified fixes yet'}
          note="From verified outcomes in memory" />
      </div>

      {impact && <AgentImpact m={impact} />}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Incidents by category" icon={Activity} className="lg:col-span-2">
          {categories.length ? <CategoryBarChart data={categories} /> : <Empty title="No incidents yet">Report an incident or run a demo scenario.</Empty>}
        </Card>
        <Card title="Learning memory" icon={Brain}
          action={<Link to="/memory" className="text-xs text-accent hover:underline">Open memory</Link>}>
          <div className="mb-4 flex items-baseline gap-2">
            <span className="text-3xl font-semibold tabular-nums">{memory.total_records}</span>
            <span className="text-sm text-ink-2">records · {memory.from_postmortems} from post-mortems</span>
          </div>
          <OutcomeBreakdown byOutcome={memory.by_outcome} />
          {memory.status.degraded && (
            <div className="mt-4"><Badge tone="serious">Degraded: {memory.status.degraded_reason}</Badge></div>
          )}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Recent incidents" icon={ListChecks} className="lg:col-span-2" bodyClass="p-2"
          action={<Link to="/incidents" className="text-xs text-accent hover:underline">View all {o.total_incidents}</Link>}>
          {o.total_incidents > o.recent_incidents.length && (
            <p className="px-3 pb-1 text-xs text-ink-3">Latest {o.recent_incidents.length} of {o.total_incidents}</p>
          )}
          {o.recent_incidents.length ? <IncidentTable incidents={o.recent_incidents} compact showMemory /> : <Empty title="No incidents yet" />}
        </Card>
        <Card title="Service health" icon={HeartPulse}>
          {services.length ? (
            <ul className="space-y-2.5">
              {services.map((s) => (
                <li key={s.service} className="flex items-center justify-between gap-2 text-sm">
                  <span className="truncate">{s.service}</span>
                  <span className="flex items-center gap-2">
                    <span className="text-xs text-ink-3">{s.incidents} inc.</span>
                    <Badge tone={s.health === 'healthy' ? 'good' : 'warning'}>{s.health}{s.open ? ` · ${s.open} open` : ''}</Badge>
                  </span>
                </li>
              ))}
            </ul>
          ) : <Empty title="No services reported yet" />}
        </Card>
      </div>

      <Card title="Agent activity" icon={Bot} className="mt-6" bodyClass="p-2"
        action={<Link to="/agents" className="text-xs text-accent hover:underline">Execution log</Link>}>
        {o.agent_activity.length ? (
          <table className="w-full text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-ink-3">
              <tr className="border-b border-line"><th className="px-3 py-2 text-left font-medium">Agent</th>
                <th className="px-3 py-2 text-right font-medium">Executions</th>
                <th className="px-3 py-2 text-right font-medium">Failures</th>
                <th className="px-3 py-2 text-right font-medium">Avg duration</th></tr>
            </thead>
            <tbody>
              {o.agent_activity.map((a) => (
                <tr key={a.agent} className="border-b border-line/60 last:border-0">
                  <td className="px-3 py-2">{AGENT_LABEL[a.agent] || a.agent}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{a.executions}</td>
                  <td className="px-3 py-2 text-right">{a.failures ? <Badge tone="critical">{a.failures}</Badge> : <span className="text-ink-3">0</span>}</td>
                  <td className="px-3 py-2 text-right font-mono text-xs tabular-nums text-ink-2">{a.avg_duration_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title="No agent executions yet" />}
      </Card>
    </>
  )
}


const TONE = { default: 'text-ink-1', good: 'text-good', warning: 'text-warning', critical: 'text-critical', accent: 'text-accent' }

function OverviewCard({ label, value, unit, sub, note, tone = 'default' }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-xl border border-line bg-surface-1 p-4">
      <div className="text-sm font-medium text-ink-2">{label}</div>
      <div className={`whitespace-nowrap text-3xl font-semibold tabular-nums ${TONE[tone]}`}>
        {value}{unit && <span className="ml-1 text-lg font-medium">{unit}</span>}
      </div>
      <div className="text-sm text-ink-1/85">{sub}</div>
      <div className="mt-auto border-t border-line pt-2 text-xs text-ink-3">{note}</div>
    </div>
  )
}

function pendingNote(o) {
  const b = o.pending_breakdown
  if (!b) return 'Not yet resolved'
  const parts = [
    b.awaiting_approval && `${b.awaiting_approval} waiting for approval`,
    b.fix_failed && `${b.fix_failed} fix failed`,
    b.in_progress && `${b.in_progress} being worked on`,
    b.escalated && `${b.escalated} escalated`,
  ].filter(Boolean)
  return parts.length ? parts.join(' · ') : 'Nothing waiting'
}

function fmtMinutes(m) {
  return m >= 10 ? Math.round(m) : Number(m.toFixed(1))
}


const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const pct = (v) => (v == null ? '-' : `${v}%`)
const min1 = (m) => Number(Number(m).toFixed(1))
function avoidedNote(examples) {
  if (!examples.length) return 'Counted once a fix has been executed'
  const action = examples[0].action_key
  const name = action.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
  const refs = [...new Set(examples.filter((e) => e.action_key === action).map((e) => e.failed_in))]
  return `e.g. “${name}” failed in ${refs.join(', ')}`
}
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`

// "Agent impact": proof the agents helped. Every number comes from GET /api/dashboard/impact,
// which calculates it from stored incidents, post-mortems and memory (no hard-coded values).
function AgentImpact({ m }) {
  const { speed: s, sla, intelligence: i } = m
  const compared = s.incidents_compared
  return (
    <section aria-labelledby="impact-title" className="mt-6 rounded-2xl border border-[#23416a] bg-[#111a26] p-6">
      <h2 id="impact-title" className="text-xl font-bold">Agent impact</h2>
      <p className="mt-1 text-sm text-ink-2">Proof the agents helped: faster resolution, fewer repeated mistakes. Calculated from your incidents and post-mortems.</p>
      <span className="mt-3 inline-block rounded-md border border-[#5a4410] px-2 py-1 text-xs text-warning">Calculated from simulated demo data</span>

      <h3 className="mt-5 text-[11px] font-semibold uppercase tracking-wider text-ink-3">Speed and business impact</h3>
      <div className="mt-2 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <OverviewCard label="Time to resolve: before → now"
          value={compared ? `${Math.round(s.before_minutes)} → ${Math.round(s.now_minutes)}` : '-'} unit={compared ? 'min' : null}
          sub={compared ? <><b className="text-good">{s.faster_percent}% faster</b> than similar past incidents</> : 'no comparison yet'}
          note="Past: verified history, same root cause · Now: post-mortem time" />
        <OverviewCard label="Time saved by agents" tone={compared ? 'good' : 'default'}
          value={compared ? min1(s.time_saved_minutes) : '-'} unit={compared ? 'min' : null}
          sub={compared ? `across ${plural(compared, 'resolved incident')}` : 'resolve an incident and submit its post-mortem'}
          note="Sum of (past time − current time)" />
        <OverviewCard label="Estimated cost saved" tone={compared ? 'good' : 'default'}
          value={compared ? inr.format(s.cost_saved_inr) : '-'}
          sub={`at ${inr.format(s.cost_per_minute_inr)} per minute of downtime`}
          note="Estimate · rate is configurable" />
        <OverviewCard label="SLA breaches" tone={sla.breach_percent ? 'critical' : sla.resolved_with_time ? 'good' : 'default'}
          value={pct(sla.breach_percent)}
          sub={sla.resolved_with_time ? 'of resolved incidents were late' : 'nothing resolved yet'}
          note={<>{sla.open_past_sla ? <span className="text-critical">{sla.open_past_sla} open {sla.open_past_sla === 1 ? 'incident is' : 'incidents are'} past SLA</span> : 'No open incidents past SLA'} · P1 60 min, P2 4 h</>} />
      </div>

      <h3 className="mt-5 text-[11px] font-semibold uppercase tracking-wider text-ink-3">Agent intelligence</h3>
      <div className="mt-2 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <OverviewCard label="Memory match rate" tone="accent" value={pct(i.memory_match.percent)}
          sub={`${i.memory_match.matched} of ${i.memory_match.analysed} incidents matched a past incident`}
          note="Agent 2 found similar verified history" />
        <OverviewCard label="Failed fixes avoided" tone="accent" value={i.failed_fixes_avoided.count}
          sub="fixes that failed before were ranked down and not used"
          note={avoidedNote(i.failed_fixes_avoided.examples)} />
        <OverviewCard label="First-fix success" tone="accent" value={pct(i.first_fix_success.percent)}
          sub={`${i.first_fix_success.first_fix} of ${i.first_fix_success.resolved} resolved on the first fix`}
          note="No trial and error" />
        <OverviewCard label="Root-cause accuracy" tone="accent" value={pct(i.root_cause_accuracy.percent)}
          sub={`${i.root_cause_accuracy.correct} of ${i.root_cause_accuracy.postmortems} post-mortems confirmed Agent 1’s root cause`}
          note="Engineer’s actual cause vs agent’s top cause" />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-line bg-surface-1 p-4">
          <h3 className="text-[15px] font-semibold">Time to resolve: before vs now</h3>
          <div className="mt-2 flex gap-4 text-xs text-ink-2">
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-ink-3" />Past similar incidents</span>
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-accent" />With ResolveIQ</span>
          </div>
          {s.by_category.length ? <BeforeNowBars rows={s.by_category} /> : (
            <p className="mt-4 text-sm text-ink-3">Appears after an incident is resolved and its post-mortem is submitted.</p>
          )}
        </div>
        <div className="rounded-xl border border-line bg-surface-1 p-4">
          <h3 className="text-[15px] font-semibold">Incidents by priority</h3>
          <PriorityBars rows={m.priorities} />
          <p className="mt-3 text-xs text-ink-3">SLA targets: P1 60 min · P2 4 h · P3 1 day · P4 3 days</p>
        </div>
      </div>
    </section>
  )
}

function BeforeNowBars({ rows }) {
  const max = Math.max(...rows.map((r) => Math.max(r.before_minutes, r.now_minutes)), 1)
  const sorted = [...rows].sort((a, b) => b.before_minutes - a.before_minutes)
  return (
    <ul className="mt-4 space-y-4" aria-label="Time to resolve before and now, by category">
      {sorted.map((r) => (
        <li key={r.category} className="grid grid-cols-[120px_1fr] items-center gap-3"
          title={`${r.category}: ${r.before_minutes} min before, ${r.now_minutes} min now (${plural(r.incidents, 'incident')})`}>
          <span className="truncate text-sm text-ink-2">{r.category}</span>
          <div className="space-y-1">
            <Bar value={r.before_minutes} max={max} className="bg-ink-3" text={`${r.before_minutes} min`} />
            <Bar value={r.now_minutes} max={max} className="bg-accent" text={`${r.now_minutes} min`} />
          </div>
        </li>
      ))}
    </ul>
  )
}

function Bar({ value, max, className, text }) {
  return (
    <div className="flex items-center gap-2">
      <div className={`h-2.5 rounded-r ${className}`} style={{ width: `${Math.max(2, (value / max) * 85)}%` }} />
      <span className="whitespace-nowrap text-xs tabular-nums text-ink-2">{text}</span>
    </div>
  )
}

const PRIORITY_COLOR = { P1: 'bg-[#f06464]', P2: 'bg-[#fb923c]', P3: 'bg-warning', P4: 'bg-ink-3' }

function PriorityBars({ rows }) {
  const max = Math.max(...rows.map((r) => r.count), 1)
  return (
    <ul className="mt-4 space-y-3" aria-label="Incidents by priority">
      {rows.map((r) => (
        <li key={r.priority} className="grid grid-cols-[110px_1fr_28px] items-center gap-3 text-sm">
          <span className="text-ink-2">{r.priority} · {r.label}</span>
          <div className="h-3 rounded bg-surface-2">
            {r.count > 0 && <div className={`h-3 rounded-r ${PRIORITY_COLOR[r.priority]}`} style={{ width: `${(r.count / max) * 100}%` }} />}
          </div>
          <span className="text-right tabular-nums">{r.count}</span>
        </li>
      ))}
    </ul>
  )
}
