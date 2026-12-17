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
