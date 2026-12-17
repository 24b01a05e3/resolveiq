import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import IncidentSubmitPage, { validateForm } from '../pages/IncidentSubmitPage'
import { fx, renderAt } from './utils'

vi.mock('../api/client', async (orig) => {
  const real = await orig()
  return { ...real, api: Object.fromEntries(Object.keys(real.api).map((k) => [k, vi.fn()])) }
})

const ok = { title: 'DB down', description: 'Payments failing for ten minutes', service: 'payments', environment: 'production', severity: '', logs: '', metrics: '', demo_fault_injection: false }

describe('validateForm', () => {
  it('accepts a valid form', () => expect(validateForm(ok, [])).toEqual({}))
  it('requires title, description and service', () => {
    const e = validateForm({ ...ok, title: 'x', description: 'short', service: ' ' }, [])
    expect(Object.keys(e).sort()).toEqual(['description', 'service', 'title'])
  })
  it('rejects invalid metrics JSON', () => expect(validateForm({ ...ok, metrics: '{bad' }, []).metrics).toMatch(/valid JSON/))
  it('rejects disallowed file types and oversized files', () => {
    expect(validateForm(ok, [{ name: 'run.exe', size: 10 }]).files).toMatch(/only .txt/)
    expect(validateForm(ok, [{ name: 'big.log', size: 3_000_000 }]).files).toMatch(/2 MB/)
  })
})

describe('Incident submission', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.demoScenarios.mockResolvedValue(fx().demoScenarios)
  })

  it('shows field errors and does not call the API for an empty form', async () => {
    renderAt(<IncidentSubmitPage />)
    fireEvent.click(await screen.findByRole('button', { name: /analy[sz]e incident|submit/i }))
    expect((await screen.findAllByRole('alert')).length).toBeGreaterThanOrEqual(3)
    expect(api.createIncident).not.toHaveBeenCalled()
  })

  it('creates, analyses and opens the incident', async () => {
    const user = userEvent.setup()
    api.createIncident.mockResolvedValue({ incident: { id: 'abc' } })
    api.analyze.mockResolvedValue({})
    renderAt(<IncidentSubmitPage />)
    await user.type(await screen.findByLabelText(/title/i), ok.title)
    await user.type(screen.getByLabelText(/description/i), ok.description)
    await user.type(screen.getByLabelText(/^service/i), ok.service)
    fireEvent.change(screen.getByLabelText(/metrics/i), { target: { value: '{"api_latency_ms": 8500}' } })
    await user.click(screen.getByRole('button', { name: /analy[sz]e incident|submit/i }))
    await waitFor(() => expect(api.analyze).toHaveBeenCalledWith('abc'))
    expect(api.createIncident.mock.calls[0][0]).toMatchObject({ title: ok.title, service: ok.service, metrics: { api_latency_ms: 8500 } })
    expect(await screen.findByTestId('navigated')).toBeInTheDocument()
  })

  it('lists demo scenarios from the backend', async () => {
    renderAt(<IncidentSubmitPage />)
    const first = Object.values(fx().demoScenarios)[0]
    expect(await screen.findByText(first.title)).toBeInTheDocument()
  })
})
