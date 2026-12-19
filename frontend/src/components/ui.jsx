// Reusable presentational components shared by every page.
import {
  Ban, CircleAlert, CircleCheck, CircleHelp, CircleX, Clock, FlaskConical, Info, LoaderCircle, ShieldAlert,
  ShieldCheck, TriangleAlert, RefreshCw } from 'lucide-react'

export function Card({ title, icon: Icon, action, children, className = '', bodyClass = 'p-5' }) {
  return (
    <section className={`rounded-xl border border-line bg-surface-1 ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold tracking-wide text-ink-1">
            {Icon && <Icon size={16} className="text-ink-2" aria-hidden />}
            {title}
          </h2>
          {action}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  )
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  )
}

export function StatTile({ label, value, hint, icon: Icon, tone = 'default' }) {
  const toneCls = { default: 'text-ink-1', critical: 'text-critical', good: 'text-good', accent: 'text-accent' }[tone]
  return (
    <div className="rounded-xl border border-line bg-surface-1 p-4">
      <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-ink-3">
        {label}
        {Icon && <Icon size={16} aria-hidden />}
      </div>
      <div className={`mt-2 text-3xl font-semibold tabular-nums ${toneCls}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-ink-3">{hint}</div>}
    </div>
  )
}

export function Button({ children, variant = 'primary', icon: Icon, loading, className = '', ...props }) {
  const v = {
    primary: 'bg-accent text-white hover:bg-[#4a9af0] disabled:bg-accent/40',
    secondary: 'border border-line bg-surface-2 text-ink-1 hover:border-ink-3 disabled:opacity-50',
    danger: 'border border-critical/50 bg-critical/10 text-[#f08a8b] hover:bg-critical/20 disabled:opacity-50',
    good: 'bg-good/90 text-white hover:bg-good disabled:bg-good/30',
    ghost: 'text-ink-2 hover:bg-surface-2 hover:text-ink-1',
  }[variant]
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed ${v} ${className}`}
      disabled={loading || props.disabled}
      {...props}
    >
      {loading ? <LoaderCircle size={16} className="animate-spin" aria-hidden /> : Icon && <Icon size={16} aria-hidden />}
      {children}
    </button>
  )
}

// Status colours are reserved for state and always paired with an icon + label.
const TONES = {
  good: 'border-good/40 bg-good/10 text-[#4cd46a]',
  warning: 'border-warning/40 bg-warning/10 text-warning',
  serious: 'border-serious/40 bg-serious/10 text-serious',
  critical: 'border-critical/50 bg-critical/10 text-[#f08a8b]',
  info: 'border-accent/40 bg-accent/10 text-[#7db6f5]',
  neutral: 'border-line bg-surface-2 text-ink-2',
}
const ICONS = { good: CircleCheck, warning: TriangleAlert, serious: CircleAlert, critical: CircleX, info: Info, neutral: CircleHelp }

export function Badge({ tone = 'neutral', icon, children, title }) {
  const Icon = icon === null ? null : icon || ICONS[tone]
  return (
    <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>
      {Icon && <Icon size={12} aria-hidden />}
      {children}
    </span>
  )
}

const STATE_TONE = {
  RECEIVED: 'neutral', ANALYZING: 'info', MEMORY_RETRIEVAL: 'info', RECOMMENDING: 'info', VALIDATING: 'info',
  AWAITING_APPROVAL: 'warning', EXECUTING_SIMULATION: 'info', VERIFYING: 'info', RESOLVED: 'good',
  FAILED: 'critical', ESCALATED: 'serious',
}
export const StateBadge = ({ state }) => <Badge tone={STATE_TONE[state] || 'neutral'}>{state?.replaceAll('_', ' ')}</Badge>

const SEV_TONE = { Critical: 'critical', High: 'serious', Medium: 'warning', Low: 'neutral' }
export const SeverityBadge = ({ severity }) =>
  severity ? <Badge tone={SEV_TONE[severity]}>{severity}</Badge> : <Badge>Unrated</Badge>

const VAL_TONE = {
  APPROVED: ['good', ShieldCheck], VALIDATED: ['good', ShieldCheck], REJECTED: ['critical', ShieldAlert],
  NEEDS_MORE_EVIDENCE: ['warning', CircleHelp], HUMAN_REVIEW_REQUIRED: ['serious', ShieldAlert],
  SUPERSEDED: ['neutral', Clock], DRAFT: ['neutral', Clock],
}
export function ValidationBadge({ outcome }) {
  const [tone, icon] = VAL_TONE[outcome] || ['neutral', CircleHelp]
  return <Badge tone={tone} icon={icon}>{outcome?.replaceAll('_', ' ')}</Badge>
}

const OUTCOME = {
  VERIFIED_SUCCESS: ['good', 'Verified success'], VERIFIED_FAILURE: ['critical', 'Verified failure'],
  UNVERIFIED: ['neutral', 'Unverified'], SUGGESTED: ['neutral', 'Suggested'], VALIDATED: ['info', 'Validated'],
  APPROVED: ['info', 'Approved'], EXECUTED: ['info', 'Executed'],
}
export function OutcomeBadge({ outcome }) {
  const [tone, label] = OUTCOME[outcome] || ['neutral', outcome]
  return <Badge tone={tone}>{label}</Badge>
}

const ACTION_TONE = {
  APPROVED: 'info', REJECTED: 'neutral', EXECUTING: 'info', EXECUTED: 'info', VERIFIED_SUCCESS: 'good',
  VERIFIED_FAILURE: 'critical', PENDING_APPROVAL: 'warning',
}
export const ActionBadge = ({ status }) => (
  <Badge tone={ACTION_TONE[status] || 'neutral'} icon={status === 'REJECTED' ? Ban : undefined}>
    {status?.replaceAll('_', ' ')}
  </Badge>
)

export function EvidenceRef({ id, onClick, suspicious }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={suspicious ? 'Quarantined: instruction-like content' : 'Evidence reference'}
      className={`rounded border px-1.5 py-0.5 font-mono text-[11px] ${suspicious
        ? 'border-critical/50 text-[#f08a8b] line-through'
        : 'border-line bg-surface-2 text-[#7db6f5] hover:border-accent'}`}
    >
      {id}
    </button>
  )
}

export function Loading({ label = 'Loading…' }) {
  return (
    <div className="flex items-center gap-2 py-10 text-sm text-ink-2" role="status">
      <LoaderCircle size={16} className="animate-spin" aria-hidden /> {label}
    </div>
  )
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-critical/40 bg-critical/10 p-4 text-sm" role="alert">
      <CircleX size={18} className="mt-0.5 shrink-0 text-critical" aria-hidden />
      <div className="flex-1">
        <div className="font-medium text-[#f08a8b]">Something went wrong</div>
        <div className="mt-1 text-ink-2">{message}</div>
      </div>
      {onRetry && <Button variant="secondary" onClick={onRetry}>Retry</Button>}
    </div>
  )
}

export function Empty({ icon: Icon = Info, title, children }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
      <Icon size={22} className="text-ink-3" aria-hidden />
      <div className="text-sm font-medium text-ink-2">{title}</div>
      {children && <div className="max-w-md text-xs text-ink-3">{children}</div>}
    </div>
  )
}

export function SimulationNotice({ children }) {
  return (
    <div className="flex items-center gap-2 rounded-lg border border-warning/30 bg-warning/5 px-3 py-2 text-xs text-warning">
      <FlaskConical size={14} aria-hidden />
      <span><strong>SIMULATION ONLY.</strong> {children || 'No real infrastructure is changed. Actions update simulated metrics.'}</span>
    </div>
  )
}

// Horizontal contribution bars for a transparent score breakdown (one hue, magnitude only).
export function ScoreBreakdown({ factors }) {
  if (!factors?.length) return null
  return (
    <ul className="space-y-1.5">
      {factors.map((f) => (
        <li key={f.name} className="grid grid-cols-[150px_1fr_52px] items-center gap-3 text-xs">
          <span className="truncate text-ink-2" title={f.note}>{f.name.replaceAll('_', ' ')}</span>
          <div className="relative h-2 rounded-full bg-surface-2" title={`${f.note} · value ${f.value} × weight ${f.weight}`}>
            <div className="absolute inset-y-0 left-0 rounded-full bg-accent" style={{ width: `${Math.max(2, (f.contribution / f.weight) * 100)}%`, maxWidth: '100%' }} />
          </div>
          <span className="text-right font-mono tabular-nums text-ink-1">+{f.contribution.toFixed(3)}</span>
          <span className="col-span-3 -mt-1 pl-[162px] text-[11px] text-ink-3">{f.note} · weight {f.weight}</span>
        </li>
      ))}
    </ul>
  )
}

export function KV({ label, children }) {
  return (
    <div>
      <div className="text-[11px] font-medium uppercase tracking-wider text-ink-3">{label}</div>
      <div className="mt-1 text-sm text-ink-1">{children}</div>
    </div>
  )
}


// Refresh button with visible feedback: spins while loading, then shows when the data was updated
// (or why the reload failed), so a click that brings no new numbers still looks like it worked.
export function RefreshButton({ loading, updatedAt, error, onClick }) {
  return (
    <span className="inline-flex items-center gap-3">
      <span className="text-xs text-ink-3" role="status" aria-live="polite">
        {loading ? 'Refreshing…' : error ? <span className="text-critical">Refresh failed: {error}</span>
          : updatedAt ? `Updated ${updatedAt.toLocaleTimeString()}` : ''}
      </span>
      <Button variant="secondary" icon={RefreshCw} loading={loading} onClick={() => onClick()}>Refresh</Button>
    </span>
  )
}
