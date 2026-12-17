// Chart primitives. Single-series magnitude charts use one hue (dark categorical slot 1);
// status colours appear only for state, always next to a text label.
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const AXIS = { stroke: '#2a2e37', tick: { fill: '#a3a9b6', fontSize: 12 }, tickLine: false }
const SERIES_1 = '#338ced'

function DarkTooltip({ active, payload, label, unit = '' }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-xs shadow-xl">
      <div className="font-medium text-ink-1">{label ?? payload[0].payload.name}</div>
      <div className="mt-0.5 tabular-nums text-ink-2">{payload[0].value}{unit}</div>
    </div>
  )
}

export function CategoryBarChart({ data, height = 240 }) {
  return (
    <div style={{ height }} role="img" aria-label="Incidents by category">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, left: -16, bottom: 0 }} barCategoryGap="28%">
          <CartesianGrid vertical={false} stroke="#22252c" />
          <XAxis dataKey="category" {...AXIS} interval={0} />
          <YAxis allowDecimals={false} {...AXIS} axisLine={false} />
          <Tooltip content={<DarkTooltip unit=" incidents" />} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
          <Bar dataKey="count" fill={SERIES_1} radius={[4, 4, 0, 0]} maxBarSize={44} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

const OUTCOME_ROWS = [
  { key: 'VERIFIED_SUCCESS', label: 'Verified success', color: '#0aac23' },
  { key: 'VERIFIED_FAILURE', label: 'Verified failure', color: '#dc3c3d' },
  { key: 'UNVERIFIED', label: 'Unverified (not used for learning)', color: '#6f7685' },
]

// Horizontal bars, each row directly labelled (status colour never carries meaning alone).
export function OutcomeBreakdown({ byOutcome = {} }) {
  const rows = OUTCOME_ROWS.map((r) => ({ ...r, value: byOutcome[r.key] || 0 }))
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="space-y-3" aria-label="Memory outcomes">
      {rows.map((r) => (
        <li key={r.key}>
          <div className="mb-1 flex justify-between text-xs">
            <span className="text-ink-2">{r.label}</span>
            <span className="font-mono tabular-nums text-ink-1">{r.value}</span>
          </div>
          <div className="h-2 rounded-full bg-surface-2" title={`${r.label}: ${r.value}`}>
            <div className="h-2 rounded-full" style={{ width: `${(r.value / max) * 100}%`, background: r.color }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

// Ranked recommendation scores - one bar per option, one hue, value labelled.
export function RankingChart({ items, height }) {
  const data = items.map((r) => ({ name: `#${r.rank} ${r.title}`, score: Number(r.score.toFixed(3)), id: r.recommendation_id }))
  return (
    <div style={{ height: height || Math.max(120, data.length * 44) }} role="img" aria-label="Recommendation ranking scores">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 40, left: 8, bottom: 4 }} barCategoryGap="30%">
          <CartesianGrid horizontal={false} stroke="#22252c" />
          <XAxis type="number" domain={[0, 1]} {...AXIS} />
          <YAxis type="category" dataKey="name" width={260} {...AXIS} axisLine={false} />
          <Tooltip content={<DarkTooltip />} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
          <Bar dataKey="score" radius={[0, 4, 4, 0]} maxBarSize={22} label={{ position: 'right', fill: '#eceef2', fontSize: 12 }}>
            {data.map((d) => <Cell key={d.id} fill={SERIES_1} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
