import { Link } from 'react-router-dom'
import { fmtDate } from '../lib/useApi'
import { Badge, SeverityBadge, StateBadge } from './ui'

export default function IncidentTable({ incidents, compact = false }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-[11px] uppercase tracking-wider text-ink-3">
          <tr className="border-b border-line">
            <th className="px-3 py-2 font-medium">Incident</th>
            <th className="px-3 py-2 font-medium">Service</th>
            {!compact && <th className="px-3 py-2 font-medium">Category</th>}
            <th className="px-3 py-2 font-medium">Severity</th>
            <th className="px-3 py-2 font-medium">Status</th>
            {!compact && <th className="px-3 py-2 font-medium">Created</th>}
          </tr>
        </thead>
        <tbody>
          {incidents.map((i) => (
            <tr key={i.id} className="border-b border-line/60 last:border-0 hover:bg-surface-2/60">
              <td className="px-3 py-2.5">
                <Link to={`/incidents/${i.id}`} className="font-medium text-ink-1 hover:text-accent">
                  <span className="font-mono text-xs text-[#7db6f5]">{i.reference}</span>{' '}
                  <span className="ml-1">{i.title}</span>
                </Link>
                {i.is_simulated && !compact && <span className="ml-2"><Badge icon={null}>simulated</Badge></span>}
              </td>
              <td className="px-3 py-2.5 text-ink-2">{i.service} <span className="text-ink-3">· {i.environment}</span></td>
              {!compact && <td className="px-3 py-2.5 text-ink-2">{i.category || '-'}</td>}
              <td className="px-3 py-2.5"><SeverityBadge severity={i.severity} /></td>
              <td className="px-3 py-2.5"><StateBadge state={i.status} /></td>
              {!compact && <td className="px-3 py-2.5 text-xs text-ink-3">{fmtDate(i.created_at)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
