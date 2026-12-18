import { Brain, Database, History, Pencil, X } from 'lucide-react'
import { useState } from 'react'
import { api, errorMessage } from '../api/client'
import { OutcomeBreakdown } from '../components/charts'
import { Badge, Button, Card, Empty, ErrorState, Loading, OutcomeBadge, PageHeader, StatTile, RefreshButton } from '../components/ui'
import { fmtDate, fmtPct, useApi } from '../lib/useApi'

const OUTCOMES = ['VERIFIED_SUCCESS', 'VERIFIED_FAILURE', 'UNVERIFIED']
const input = 'w-full rounded-lg border border-line bg-surface-0 px-3 py-2 text-sm outline-none focus:border-accent'

function CorrectionDrawer({ record, onClose, onSaved }) {
  const history = useApi(() => api.resolutionHistory(record.id), [record.id])
  const [form, setForm] = useState({ outcome_status: record.outcome_status, reason: '', actor: localStorage.getItem('resolveiq.approver') || '' })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  async function save(deactivate = false) {
    setBusy(true); setErr(null)
    try {
      await api.correctMemory(record.id, deactivate ? { is_active: false, reason: form.reason, actor: form.actor }
        : { outcome_status: form.outcome_status, reason: form.reason, actor: form.actor })
      await onSaved()
      onClose()
    } catch (e) { setErr(errorMessage(e)) } finally { setBusy(false) }
  }
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={onClose} role="dialog" aria-modal="true" aria-label={`Correct ${record.incident_ref}`}>
      <div className="h-full w-full max-w-lg overflow-y-auto border-l border-line bg-surface-1 p-6" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-semibold"><span className="font-mono text-[#7db6f5]">{record.incident_ref}</span> · memory correction</h2>
          <button onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <p className="mb-4 text-sm text-ink-2">{record.title}: {record.solution_title}</p>
        <div className="space-y-3">
          <label className="block"><span className="mb-1 block text-xs text-ink-2">Outcome status</span>
            <select className={input} value={form.outcome_status} onChange={(e) => setForm({ ...form, outcome_status: e.target.value })}>
              {OUTCOMES.map((o) => <option key={o}>{o}</option>)}
            </select></label>
          <label className="block"><span className="mb-1 block text-xs text-ink-2">Reason (required)</span>
            <input className={input} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
          <label className="block"><span className="mb-1 block text-xs text-ink-2">Your name</span>
            <input className={input} value={form.actor} onChange={(e) => setForm({ ...form, actor: e.target.value })} /></label>
          {err && <div className="text-xs text-[#f08a8b]" role="alert">{err}</div>}
          <div className="flex gap-2">
            <Button loading={busy} onClick={() => save(false)}>Save correction</Button>
            <Button variant="danger" disabled={busy} onClick={() => save(true)}>Deactivate record</Button>
          </div>
        </div>
        <h3 className="mb-2 mt-8 flex items-center gap-2 text-sm font-semibold"><History size={14} aria-hidden />Version history</h3>
        {history.loading ? <Loading /> : (
          <ol className="space-y-2">
            {(history.data || []).map((h) => (
              <li key={h.version + h.action} className="rounded-lg border border-line bg-surface-0 p-3 text-xs">
                <div className="flex justify-between"><span className="font-medium">v{h.version} · {h.action}</span><span className="text-ink-3">{fmtDate(h.at)}</span></div>
                <div className="mt-1 text-ink-2">by {h.actor} · {h.reason}</div>
                {Object.keys(h.previous || {}).length > 0 && <div className="mt-1 font-mono text-ink-3">{JSON.stringify(h.previous)} → {JSON.stringify(h.new)}</div>}
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}

export default function MemoryPage() {
  const [editing, setEditing] = useState(null)
  const [rebuild, setRebuild] = useState(null)
  const [filter, setFilter] = useState('ALL')
  const { data, error, loading, updatedAt, reload } = useApi(async () => {
    const [stats, records] = await Promise.all([api.memoryStats(), api.resolutions()])
    return { stats, records }
  }, [])

  async function doRebuild() {
    setRebuild({ busy: true })
    try { setRebuild({ result: await api.rebuildMemory() }); reload({ silent: true }) } catch (e) { setRebuild({ error: errorMessage(e) }) }
  }

  if (loading && !data) return <Loading label="Loading memory…" />
  if (error && !data) return <ErrorState message={error} onRetry={reload} />
  const { stats, records } = data
  const st = stats.status
  const rows = records.filter((r) => filter === 'ALL' || r.outcome_status === filter)
  return (
    <>
      <PageHeader title="Historical memory" subtitle="SQLite is the source of truth; the vector index is a retrieval aid that can be rebuilt from it."
        actions={<>
          <RefreshButton loading={loading} updatedAt={updatedAt} error={error} onClick={reload} />
          <Button variant="secondary" icon={Database} loading={rebuild?.busy} onClick={doRebuild}>Rebuild vector index</Button>
        </>} />
      {rebuild?.busy && <div className="mb-4"><Badge tone="info">Re-indexing every record. With Hindsight this calls an LLM per record and can take a few minutes; keep this page open.</Badge></div>}
      {rebuild?.result && <div className="mb-4"><Badge tone="good">Rebuilt {rebuild.result.rebuilt}/{rebuild.result.total} records into the {rebuild.result.backend} index</Badge></div>}
      {rebuild?.error && <div className="mb-4"><ErrorState message={rebuild.error} /></div>}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile label="Active records" value={stats.total_records} icon={Brain} />
        <StatTile label="From post-mortems" value={stats.from_postmortems} hint="learned from resolved incidents" />
        <StatTile label="Verified success rate" value={fmtPct(stats.verified_success_rate)} tone="accent" />
        <StatTile label="Vector index" value={st.vector_count ?? '-'} hint={`${st.vector_backend} · ${st.embedder || 'n/a'}`} />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Outcomes in memory" icon={Brain}>
          <OutcomeBreakdown byOutcome={stats.by_outcome} />
          <div className="mt-5 text-xs text-ink-3">
            Index status: {st.degraded ? <Badge tone="serious">Degraded: {st.degraded_reason}</Badge> : <Badge tone="good">Healthy</Badge>}
            <div className="mt-2">{st.sqlite_indexed_records}/{st.sqlite_active_records} SQLite records indexed.</div>
          </div>
        </Card>
        <Card title="Historical resolutions" icon={Database} className="lg:col-span-2" bodyClass="p-2"
          action={<select aria-label="Filter by outcome" className="rounded-md border border-line bg-surface-0 px-2 py-1 text-xs" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="ALL">All outcomes</option>{OUTCOMES.map((o) => <option key={o}>{o}</option>)}
          </select>}>
          {rows.length ? (
            <div className="max-h-[560px] overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 bg-surface-1 text-[11px] uppercase tracking-wider text-ink-3">
                  <tr className="border-b border-line"><th className="px-3 py-2">Incident</th><th className="px-3 py-2">Root cause</th>
                    <th className="px-3 py-2">Resolution</th><th className="px-3 py-2">Outcome</th><th className="px-3 py-2">v</th><th className="px-3 py-2" /></tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="border-b border-line/60">
                      <td className="px-3 py-2">
                        <div className="font-mono text-xs text-[#7db6f5]">{r.incident_ref}</div>
                        <div className="text-xs text-ink-2">{r.service} · {r.environment}</div>
                        <div className="mt-1 flex gap-1">{r.source === 'postmortem' && <Badge tone="info" icon={null}>post-mortem</Badge>}{r.is_simulated && <Badge icon={null}>simulated</Badge>}</div>
                      </td>
                      <td className="px-3 py-2 text-xs">{r.root_cause}</td>
                      <td className="px-3 py-2 text-xs text-ink-2">{r.solution_title}<div className="font-mono text-[11px] text-ink-3">{r.action_key}{r.recovery_time_minutes != null ? ` · ${r.recovery_time_minutes} min` : ''}</div></td>
                      <td className="px-3 py-2"><OutcomeBadge outcome={r.outcome_status} /></td>
                      <td className="px-3 py-2 font-mono text-xs text-ink-3">{r.version}</td>
                      <td className="px-3 py-2"><Button variant="ghost" className="!p-1.5" aria-label={`Correct ${r.incident_ref}`} onClick={() => setEditing(r)}><Pencil size={14} /></Button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty title="No records for this filter" />}
        </Card>
      </div>
      {editing && <CorrectionDrawer record={editing} onClose={() => setEditing(null)} onSaved={() => reload({ silent: true })} />}
    </>
  )
}
