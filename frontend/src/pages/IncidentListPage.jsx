import { CirclePlus, ListChecks, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import IncidentTable from '../components/IncidentTable'
import { Button, Card, Empty, ErrorState, Loading, PageHeader, RefreshButton } from '../components/ui'
import { useApi } from '../lib/useApi'

const STATUS_FILTERS = ['ALL', 'AWAITING_APPROVAL', 'RESOLVED', 'FAILED', 'ESCALATED', 'RECEIVED']

export default function IncidentListPage() {
  const { data, error, loading, updatedAt, reload } = useApi(() => api.listIncidents(), [])
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('ALL')

  const rows = useMemo(() => (data || []).filter((i) =>
    (status === 'ALL' || i.status === status)
    && `${i.reference} ${i.title} ${i.service} ${i.category}`.toLowerCase().includes(q.toLowerCase())), [data, q, status])

  return (
    <>
      <PageHeader title="Incidents" subtitle="Every incident processed by the four-agent workflow."
        actions={<>
          <RefreshButton loading={loading} updatedAt={updatedAt} error={error} onClick={reload} />
          <Link to="/incidents/new"><Button icon={CirclePlus}>Report incident</Button></Link>
        </>} />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label className="relative">
          <span className="sr-only">Search incidents</span>
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search reference, title, service…"
            className="w-72 rounded-lg border border-line bg-surface-1 py-2 pl-8 pr-3 text-sm outline-none focus:border-accent" />
        </label>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Filter by status">
          {STATUS_FILTERS.map((s) => (
            <button key={s} onClick={() => setStatus(s)}
              className={`rounded-md px-2.5 py-1.5 text-xs ${status === s ? 'bg-accent/15 text-[#7db6f5]' : 'text-ink-2 hover:bg-surface-2'}`}>
              {s.replaceAll('_', ' ')}
            </button>
          ))}
        </div>
      </div>
      <Card bodyClass="p-2">
        {loading && !data ? <Loading /> : error ? <ErrorState message={error} onRetry={reload} />
          : rows.length ? <IncidentTable incidents={rows} />
            : <Empty icon={ListChecks} title="No incidents match">Try another filter or report a new incident.</Empty>}
      </Card>
    </>
  )
}
