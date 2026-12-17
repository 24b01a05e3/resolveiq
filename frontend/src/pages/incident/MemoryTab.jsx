import { Brain, ChevronDown, ChevronRight, Info, Sparkles, TrendingDown, TrendingUp, Minus } from 'lucide-react'
import { Fragment, useState } from 'react'
import { Badge, Card, Empty, OutcomeBadge, ScoreBreakdown } from '../../components/ui'

function Influence({ stat }) {
  const s = stat.weighted_outcome_score
  const [Icon, tone, word] = s > 0 ? [TrendingUp, 'good', 'Promotes'] : s < 0 ? [TrendingDown, 'critical', 'Demotes'] : [Minus, 'neutral', 'Neutral']
  return (
    <div className="rounded-lg border border-line bg-surface-0 p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-sm">{stat.action_key}</span>
        <Badge tone={tone} icon={Icon}>{word} · {s >= 0 ? '+' : ''}{s.toFixed(2)}</Badge>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
        <div className="rounded bg-surface-2 py-1.5"><div className="text-base font-semibold tabular-nums text-[#4cd46a]">{stat.verified_successes}</div>success</div>
        <div className="rounded bg-surface-2 py-1.5"><div className="text-base font-semibold tabular-nums text-[#f08a8b]">{stat.verified_failures}</div>failure</div>
        <div className="rounded bg-surface-2 py-1.5"><div className="text-base font-semibold tabular-nums text-ink-2">{stat.unverified}</div>unverified</div>
      </div>
      <p className="mt-3 text-xs text-ink-2">{stat.explanation}</p>
      {stat.avg_success_recovery_minutes != null && <p className="mt-1 text-xs text-ink-3">Average verified recovery: {stat.avg_success_recovery_minutes} min</p>}
    </div>
  )
}

export default function MemoryTab({ memory, analyzed }) {
  const [open, setOpen] = useState(null)
  if (!analyzed) return <Card><Empty icon={Brain} title="Memory retrieval runs after analysis" /></Card>
  if (!memory) return <Card><Empty icon={Brain} title="Memory results unavailable" /></Card>
  const stats = Object.values(memory.action_stats)
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={memory.memory_backend === 'hindsight' ? 'info' : 'neutral'} icon={Brain}>Memory: {memory.memory_backend === 'hindsight' ? 'Hindsight' : memory.memory_backend}</Badge>
        <Badge tone={memory.degraded ? 'serious' : 'good'}>Retrieval: {memory.retrieval_mode}</Badge>
        {memory.notes.filter((n) => !n.startsWith('History')).map((n) => <Badge key={n} tone="info">{n}</Badge>)}
      </div>

      {(memory.reflection || memory.reflection_error) && (
        <Card title="Hindsight reflection" icon={Sparkles}
          action={<Badge tone="warning" icon={null}>advisory · not used for ranking</Badge>}>
          {memory.reflection
            ? <p className="whitespace-pre-line text-sm text-ink-1">{memory.reflection}</p>
            : <p className="text-sm text-ink-3">Hindsight could not reflect this time ({memory.reflection_error}). Retrieval and ranking still ran.</p>}
          <p className="mt-3 text-xs text-ink-3">
            Agent 2 asked Hindsight what worked for similar past incidents. Rankings use only verified outcomes stored in memory, so this text can explain history but cannot promote an unproven fix.
          </p>
        </Card>
      )}

      <Card title="How verified history influences ranking" icon={TrendingUp}>
        {stats.length ? <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{stats.map((s) => <Influence key={s.action_key} stat={s} />)}</div>
          : <Empty title="No relevant same-root-cause history">Recommendations rely on runbooks only.</Empty>}
        <p className="mt-4 flex items-start gap-2 text-xs text-ink-3">
          <Info size={14} className="mt-0.5 shrink-0" aria-hidden />
          Only verified outcomes from incidents with the same root cause count. Score = Σ(±relevance) ÷ (Σ relevance + 1), where the +1 is a neutral prior,
          so more verified evidence carries more weight. Unverified outcomes are shown but ignored.
        </p>
      </Card>

      <Card title={`Similar previous incidents (${memory.similar_incidents.length})`} icon={Brain} bodyClass="p-2">
        {memory.similar_incidents.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-ink-3">
                <tr className="border-b border-line">
                  <th className="px-3 py-2" /><th className="px-3 py-2">Incident</th><th className="px-3 py-2">Root cause</th>
                  <th className="px-3 py-2">Previous solution</th><th className="px-3 py-2">Outcome</th>
                  <th className="px-3 py-2 text-right">Recovery</th><th className="px-3 py-2 text-right">Similarity</th>
                  <th className="px-3 py-2 text-right">Relevance</th>
                </tr>
              </thead>
              <tbody>
                {memory.similar_incidents.map((s) => (
                  <Fragment key={s.historical_id}>
                    <tr className="cursor-pointer border-b border-line/60 hover:bg-surface-2/60" onClick={() => setOpen(open === s.historical_id ? null : s.historical_id)}>
                      <td className="px-3 py-2 text-ink-3">{open === s.historical_id ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</td>
                      <td className="px-3 py-2">
                        <div className="font-mono text-xs text-[#7db6f5]">{s.incident_ref}</div>
                        <div className="text-xs text-ink-2">{s.title} · {s.service} · {s.environment}</div>
                      </td>
                      <td className="px-3 py-2 text-xs">
                        {s.root_cause}
                        {s.root_cause_matched && <div className="mt-1"><Badge tone="info" icon={null}>same root cause</Badge></div>}
                      </td>
                      <td className="px-3 py-2 text-xs text-ink-2">{s.solution_title}<div className="font-mono text-[11px] text-ink-3">{s.action_key}</div></td>
                      <td className="px-3 py-2"><OutcomeBadge outcome={s.outcome_status} /></td>
                      <td className="px-3 py-2 text-right text-xs tabular-nums text-ink-2">{s.recovery_time_minutes != null ? `${s.recovery_time_minutes} min` : '-'}</td>
                      <td className="px-3 py-2 text-right font-mono text-xs tabular-nums">{s.semantic_similarity.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right font-mono text-xs tabular-nums text-ink-1">{s.relevance_score.toFixed(3)}</td>
                    </tr>
                    {open === s.historical_id && (
                      <tr className="border-b border-line/60 bg-surface-0">
                        <td /><td colSpan={7} className="px-3 py-4">
                          <div className="mb-2 text-[11px] uppercase tracking-wider text-ink-3">Relevance score breakdown · source: {s.source}</div>
                          <ScoreBreakdown factors={s.score_breakdown} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Empty title="No similar incidents found" />}
      </Card>
    </div>
  )
}
