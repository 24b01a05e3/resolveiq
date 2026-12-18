import { Activity, Bot, Brain, HeartPulse, ListChecks, RefreshCw, Siren } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { CategoryBarChart, OutcomeBreakdown } from '../components/charts'
import IncidentTable from '../components/IncidentTable'
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader } from '../components/ui'
import { AGENT_LABEL } from '../lib/labels'
import { fmtPct, useApi } from '../lib/useApi'


export default function OverviewPage() {
  const { data, error, loading, reload } = useApi(async () => {
    const [overview, categories, services, memory] = await Promise.all([
      api.overview(), api.categories(), api.serviceHealth(), api.memoryStats(),
    ])
    return { overview, categories, services, memory }
  }, [])

  if (loading && !data) return <Loading label="Loading dashboard…" />
  if (error && !data) return <ErrorState message={error} onRetry={reload} />
  const { overview: o, categories, services, memory } = data
  const pending = o.pending_incidents ?? (o.open_incidents + o.escalated_incidents)

  return (
    <>
      <PageHeader
        title="Operations overview"
        subtitle="Live statistics from the ResolveIQ backend. Demo data is simulated."
        actions={<>
          <Button variant="secondary" icon={RefreshCw} onClick={() => reload()}>Refresh</Button>
          <Link to="/incidents/new"><Button icon={Siren}>Report incident</Button></Link>
        </>}
      />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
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
          note="Simulated recovery time" />
        <OverviewCard label="Fix success rate" value={fmtPct(o.verified_success_rate)} tone="accent"
          sub={o.verified_outcomes ? `${o.verified_successes} of ${o.verified_outcomes} verified fixes worked` : 'no verified fixes yet'}
          note="From verified outcomes in memory" />
      </div>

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
          {o.recent_incidents.length ? <IncidentTable incidents={o.recent_incidents} compact /> : <Empty title="No incidents yet" />}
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
