import { BookOpen, ChartBar, History, Lightbulb, ShieldAlert, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api/client'
import { RankingChart } from '../../components/charts'
import { Badge, Button, Card, Empty, ErrorState, KV, Loading, OutcomeBadge, ScoreBreakdown, ValidationBadge } from '../../components/ui'
import { useApi } from '../../lib/useApi'
import { Refs } from './evidence'

const RISK_TONE = { Low: 'good', Medium: 'warning', High: 'critical' }

export function RecommendationCard({ r }) {
  return (
    <article className="rounded-xl border border-line bg-surface-1" aria-label={`Recommendation ${r.recommendation_id}`}>
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="grid h-7 w-7 place-items-center rounded-md bg-accent/15 text-sm font-semibold text-[#7db6f5]">#{r.rank}</span>
            <h3 className="font-semibold">{r.title}</h3>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs text-ink-3">{r.recommendation_id}</span>
            <Badge icon={null}>{r.kind}</Badge>
            <ValidationBadge outcome={r.status} />
            <Badge tone={RISK_TONE[r.risk_level]}>Risk: {r.risk_level}</Badge>
            {r.kind === 'remediation' && (r.evidence_backed ? <Badge tone="info" icon={null}>evidence-backed</Badge> : <Badge tone="warning">exploratory</Badge>)}
            {r.requires_human_approval && <Badge tone="info" icon={ShieldAlert}>Human approval required</Badge>}
            {r.attempt > 0 && <Badge icon={null}>correction attempt {r.attempt}</Badge>}
          </div>
        </div>
        <div className="text-right">
          <div className="text-[11px] uppercase tracking-wider text-ink-3">Ranking score</div>
          <div className="text-2xl font-semibold tabular-nums">{r.score.toFixed(3)}</div>
        </div>
      </header>
      <div className="grid gap-6 p-5 lg:grid-cols-2">
        <div className="space-y-4">
          {r.root_cause_addressed && <KV label="Root cause addressed">{r.root_cause_addressed}</KV>}
          <KV label="Step-by-step (from approved runbook)">
            <ol className="mt-1 list-inside list-decimal space-y-1 text-sm text-ink-2">{r.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          </KV>
          <KV label="Expected benefit"><span className="text-ink-2">{r.expected_benefit}</span></KV>
          <div className="grid grid-cols-2 gap-4">
            <KV label="Preconditions">{r.preconditions.length ? <ul className="list-inside list-disc text-xs text-ink-2">{r.preconditions.map((p) => <li key={p}>{p}</li>)}</ul> : <span className="text-xs text-ink-3">none</span>}</KV>
            <KV label="Side effects">{r.side_effects.length ? <ul className="list-inside list-disc text-xs text-ink-2">{r.side_effects.map((p) => <li key={p}>{p}</li>)}</ul> : <span className="text-xs text-ink-3">none</span>}</KV>
          </div>
          <KV label={<span className="flex items-center gap-1"><Undo2 size={12} aria-hidden />Rollback</span>}><span className="text-xs text-ink-2">{r.rollback || <span className="text-[#f08a8b]">missing</span>}</span></KV>
        </div>
        <div className="space-y-4">
          <KV label="Why this ranks here">
            <p className="mb-3 text-xs text-ink-2">{r.ranking_summary}</p>
            <ScoreBreakdown factors={r.ranking_explanation} />
          </KV>
          <KV label="Supporting evidence"><Refs ids={r.evidence_refs} /></KV>
          <KV label={<span className="flex items-center gap-1"><History size={12} aria-hidden />Historical references</span>}>
            {r.historical_refs.length ? (
              <ul className="flex flex-wrap gap-2">
                {r.historical_refs.map((h) => (
                  <li key={h} className="flex items-center gap-1.5 rounded-md border border-line bg-surface-0 px-2 py-1">
                    <span className="font-mono text-xs">{h}</span>
                    {r.claimed_historical_outcomes?.[h] && <OutcomeBadge outcome={r.claimed_historical_outcomes[h]} />}
                  </li>
                ))}
              </ul>
            ) : <span className="text-xs text-ink-3">none</span>}
          </KV>
          <KV label={<span className="flex items-center gap-1"><BookOpen size={12} aria-hidden />Runbook</span>}>
            <span className="font-mono text-xs">{r.runbook_refs.join(', ') || '-'}</span>
            {r.action_key && <span className="ml-2 text-xs text-ink-3">action <span className="font-mono">{r.action_key}</span></span>}
          </KV>
          <KV label="Confidence"><span className="text-xs text-ink-2">{r.confidence.toFixed(2)} · {r.confidence_explanation}</span></KV>
        </div>
      </div>
    </article>
  )
}

export default function RecommendationsTab({ incidentId, current }) {
  const [all, setAll] = useState(false)
  const allAttempts = useApi(() => (all ? api.recommendations(incidentId, true) : Promise.resolve(null)), [all, incidentId])
  const list = all ? allAttempts.data : current
  if (!current.length) return <Card><Empty icon={Lightbulb} title="No recommendations yet" /></Card>
  return (
    <div className="space-y-6">
      <Card title="Ranked solutions (latest attempt)" icon={ChartBar}
        action={<Button variant="ghost" className="!py-1 text-xs" onClick={() => setAll(!all)}>{all ? 'Show latest attempt only' : 'Show all correction attempts'}</Button>}>
        <RankingChart items={current} />
        <p className="mt-2 text-xs text-ink-3">Score = 0.40 × hypothesis confidence + 0.35 × verified history + 0.15 × runbook fit + 0.10 × recovery speed.</p>
      </Card>
      {all && allAttempts.loading && <Loading />}
      {all && allAttempts.error && <ErrorState message={allAttempts.error} />}
      {list?.map((r) => <RecommendationCard key={r.db_id} r={r} />)}
    </div>
  )
}
