import { Activity, Bot, Brain, CircleCheck, Clock, HeartPulse, ListChecks, RefreshCw, Siren, TrendingUp } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { CategoryBarChart, OutcomeBreakdown } from '../components/charts'
import IncidentTable from '../components/IncidentTable'
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, StatTile } from '../components/ui'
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

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-6">
        <StatTile label="Total incidents" value={o.total_incidents} icon={ListChecks} />
        <StatTile label="Critical" value={o.critical_incidents} icon={Siren} tone={o.critical_incidents ? 'critical' : 'default'} />
        <StatTile label="Open" value={o.open_incidents} icon={Activity} hint={`${o.escalated_incidents} escalated`} />
        <StatTile label="Resolved" value={o.resolved_incidents} icon={CircleCheck} tone={o.resolved_incidents ? 'good' : 'default'} />
        <StatTile label="Avg resolution" value={o.avg_resolution_minutes == null ? '-' : `${o.avg_resolution_minutes}m`} icon={Clock} hint="simulated recovery" />
        <StatTile label="Verified success" value={fmtPct(o.verified_success_rate)} icon={TrendingUp} hint="of verified outcomes in memory" tone="accent" />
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
          action={<Link to="/incidents" className="text-xs text-accent hover:underline">View all</Link>}>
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
