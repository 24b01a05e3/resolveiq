import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import AgentsPage from '../pages/AgentsPage'
import OverviewPage from '../pages/OverviewPage'
import { fx, renderAt } from './utils'

vi.mock('../api/client', async (orig) => {
  const real = await orig()
  return { ...real, api: Object.fromEntries(Object.keys(real.api).map((k) => [k, vi.fn()])) }
})

describe('Overview dashboard', () => {
  beforeEach(() => {
    const f = fx()
    api.overview.mockResolvedValue(f.overview)
    api.categories.mockResolvedValue(f.categories)
    api.serviceHealth.mockResolvedValue(f.serviceHealth)
    api.memoryStats.mockResolvedValue(f.memoryStats)
  })

  it('renders KPI tiles, recent incidents and memory stats from the API', async () => {
    const f = fx()
    renderAt(<OverviewPage />)
    expect(await screen.findByText('Operations overview')).toBeInTheDocument()
    expect(screen.getByText('Total incidents')).toBeInTheDocument()
    expect(screen.getByText(String(f.memoryStats.total_records))).toBeInTheDocument()
    for (const inc of f.overview.recent_incidents) expect(screen.getAllByText(inc.reference).length).toBeGreaterThan(0)
    expect(api.overview).toHaveBeenCalledTimes(1)
  })

  it('explains each card and limits recent incidents to the latest 6', async () => {
    const f = fx()
    const many = Array.from({ length: 6 }, (_, i) => ({ ...f.overview.recent_incidents[0], id: i + 100, reference: `INC-${900 + i}` }))
    api.overview.mockResolvedValue({
      ...f.overview, total_incidents: 14, recent_incidents: many,
      pending_incidents: 7, pending_breakdown: { awaiting_approval: 6, fix_failed: 1, in_progress: 0, escalated: 0 },
      critical_pending: 2, verified_successes: 9, verified_outcomes: 11,
    })
    renderAt(<OverviewPage />)
    expect(await screen.findByText('reported so far')).toBeInTheDocument()
    expect(screen.getByText('6 waiting for approval · 1 fix failed')).toBeInTheDocument()
    expect(screen.getByText('2 still pending')).toBeInTheDocument()
    expect(screen.getByText('9 of 11 verified fixes worked')).toBeInTheDocument()
    expect(screen.getByText(/Latest 6 of 14/)).toBeInTheDocument()
    expect(screen.getByText('View all 14')).toBeInTheDocument()
  })

  it('shows the Agent impact section calculated by the backend', async () => {
    api.impact.mockResolvedValue({
      speed: { before_minutes: 56.5, now_minutes: 12, faster_percent: 79, incidents_compared: 1, time_saved_minutes: 44.5,
        cost_per_minute_inr: 5000, cost_saved_inr: 222500,
        by_category: [{ category: 'Database', before_minutes: 56.5, now_minutes: 12, incidents: 1 }] },
      sla: { breach_percent: 0, breached: 0, resolved_with_time: 1, open_past_sla: 2 },
      intelligence: {
        memory_match: { matched: 5, analysed: 6, percent: 83 },
        failed_fixes_avoided: { count: 4, examples: [{ incident: 'INC-1001', action_key: 'restart_app_service', failed_in: 'INC-101' }] },
        first_fix_success: { first_fix: 1, resolved: 1, percent: 100 },
        root_cause_accuracy: { correct: 1, postmortems: 1, percent: 100 },
      },
      priorities: [{ priority: 'P1', label: 'Critical', count: 3 }, { priority: 'P2', label: 'High', count: 1 },
        { priority: 'P3', label: 'Medium', count: 0 }, { priority: 'P4', label: 'Low', count: 0 }],
    })
    renderAt(<OverviewPage />)
    expect(await screen.findByText('Agent impact')).toBeInTheDocument()
    expect(screen.getByText(/57 → 12/)).toBeInTheDocument()
    expect(screen.getByText('79% faster')).toBeInTheDocument()
    expect(screen.getByText('₹2,22,500')).toBeInTheDocument()
    expect(screen.getByText('5 of 6 incidents matched a past incident')).toBeInTheDocument()
    expect(screen.getByText('e.g. “Restart app service” failed in INC-101')).toBeInTheDocument()
    expect(screen.getByText('2 open incidents are past SLA')).toBeInTheDocument()
  })

  it('still loads the dashboard when the impact endpoint fails', async () => {
    api.impact.mockRejectedValue(new Error('404'))
    renderAt(<OverviewPage />)
    expect(await screen.findByText('Total incidents')).toBeInTheDocument()
    expect(screen.queryByText('Agent impact')).not.toBeInTheDocument()
  })

  it('Refresh reloads the data and shows when it was updated', async () => {
    renderAt(<OverviewPage />)
    await screen.findByText('Total incidents')
    expect(screen.getByText(/^Updated /)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /refresh/i }))
    await waitFor(() => expect(api.overview).toHaveBeenCalledTimes(2))
    expect(await screen.findByText(/^Updated /)).toBeInTheDocument()
  })

  it('shows an error with a retry button when the backend is down', async () => {
    api.overview.mockRejectedValue(new Error('Network Error'))
    renderAt(<OverviewPage />)
    expect(await screen.findByText(/Network Error/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument()
  })
})

describe('Agent activity page', () => {
  it('lists every agent with its execution count and the provider mode', async () => {
    const f = fx()
    api.agentExecutions.mockResolvedValue(f.agentExecutions)
    api.provider.mockResolvedValue(f.provider)
    renderAt(<AgentsPage />)
    expect(await screen.findAllByText(/Incident Analysis/)).not.toHaveLength(0)
    for (const name of ['Memory & Learning', 'Validation & Safety']) expect(screen.getAllByText(new RegExp(name)).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/mock/i).length).toBeGreaterThan(0)
    const table = screen.getByRole('table')
    expect(within(table).getAllByRole('row').length).toBeGreaterThan(1)
  })
})
