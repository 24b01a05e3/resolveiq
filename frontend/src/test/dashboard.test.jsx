import { screen, within } from '@testing-library/react'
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
