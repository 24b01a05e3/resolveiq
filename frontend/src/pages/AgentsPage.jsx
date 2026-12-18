import { Bot, CircleCheck, CircleX } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, StatTile, RefreshButton } from '../components/ui'
import { AGENT_LABEL } from '../lib/labels'
import { fmtDate, useApi } from '../lib/useApi'

export default function AgentsPage() {
  const [agent, setAgent] = useState('ALL')
  const { data, error, loading, updatedAt, reload } = useApi(async () => {
    const [runs, provider] = await Promise.all([api.agentExecutions(300), api.provider()])
    return { runs, provider }
  }, [])
  if (loading && !data) return <Loading label="Loading agent activity…" />
  if (error && !data) return <ErrorState message={error} onRetry={reload} />
  const { runs, provider } = data
  const rows = runs.filter((r) => agent === 'ALL' || r.agent === agent)
  return (
    <>
      <PageHeader title="Agent activity" subtitle="Every agent execution, with timing, inputs, outputs and errors."
        actions={<RefreshButton loading={loading} updatedAt={updatedAt} error={error} onClick={reload} />} />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        {Object.entries(AGENT_LABEL).map(([k, label]) => {
          const mine = runs.filter((r) => r.agent === k)
          return <StatTile key={k} label={label.split(' · ')[1]} value={mine.length} icon={Bot}
            hint={`${mine.filter((r) => r.status === 'FAILED').length} failed · ${label.split(' · ')[0]}`} />
        })}
        <StatTile label="LLM provider" value={provider.active === 'mock' ? 'MOCK' : provider.active} hint={provider.note || `configured: ${provider.configured}`} tone="accent" />
      </div>
      <Card className="mt-6" title="Execution history" icon={Bot} bodyClass="p-2"
        action={<select aria-label="Filter by agent" className="rounded-md border border-line bg-surface-0 px-2 py-1 text-xs" value={agent} onChange={(e) => setAgent(e.target.value)}>
          <option value="ALL">All agents</option>{Object.entries(AGENT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>}>
        {rows.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-ink-3">
                <tr className="border-b border-line"><th className="px-3 py-2">Agent</th><th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Input</th><th className="px-3 py-2">Output</th><th className="px-3 py-2 text-right">Duration</th><th className="px-3 py-2">When</th></tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className="border-b border-line/60 align-top">
                    <td className="px-3 py-2 text-xs">
                      <div className="font-medium text-ink-1">{AGENT_LABEL[r.agent] || r.agent}</div>
                      {r.incident_id && <Link className="text-[11px] text-accent hover:underline" to={`/incidents/${r.incident_id}?tab=agents`}>open incident</Link>}
                    </td>
                    <td className="px-3 py-2">{r.status === 'SUCCESS' ? <Badge tone="good" icon={CircleCheck}>SUCCESS</Badge> : <Badge tone="critical" icon={CircleX}>FAILED</Badge>}</td>
                    <td className="max-w-xs px-3 py-2 text-xs text-ink-2">{r.input_summary}</td>
                    <td className="max-w-md px-3 py-2 text-xs text-ink-1">{r.output_summary}{r.error && <div className="text-[#f08a8b]">{r.error}</div>}</td>
                    <td className="px-3 py-2 text-right font-mono text-xs tabular-nums text-ink-2">{r.duration_ms} ms</td>
                    <td className="whitespace-nowrap px-3 py-2 text-[11px] text-ink-3">{fmtDate(r.at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty icon={Bot} title="No agent executions yet">Run a demo scenario to see the agents work.</Empty>}
      </Card>
    </>
  )
}
