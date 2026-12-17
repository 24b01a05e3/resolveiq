import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import AgentsTab from '../pages/incident/AgentsTab'
import MemoryTab from '../pages/incident/MemoryTab'
import RecommendationsTab, { RecommendationCard } from '../pages/incident/RecommendationsTab'
import RemediationTab from '../pages/incident/RemediationTab'
import ValidationTab from '../pages/incident/ValidationTab'
import { fx, renderAt } from './utils'

vi.mock('../api/client', async (orig) => {
  const real = await orig()
  return { ...real, api: Object.fromEntries(Object.keys(real.api).map((k) => [k, vi.fn()])) }
})

beforeEach(() => { vi.clearAllMocks(); localStorage.clear() })

describe('Agent activity tab', () => {
  it('shows the four-agent pipeline with status and run counts', () => {
    renderAt(<AgentsTab history={fx().history} />)
    expect(screen.getByText('Orchestrator pipeline')).toBeInTheDocument()
    expect(screen.getAllByText('SUCCESS').length).toBeGreaterThanOrEqual(4)
    // the correction loop ran Agent 3 and Agent 4 twice
    expect(screen.getAllByText('2 runs').length).toBe(2)
  })
})

describe('Recommendations', () => {
  it('renders ranked cards with score, runbook, evidence and approval badge', () => {
    const recs = fx().incident.recommendations
    renderAt(<RecommendationsTab incidentId="x" current={recs} />)
    const first = screen.getByRole('article', { name: `Recommendation ${recs[0].recommendation_id}` })
    expect(within(first).getByText('#1')).toBeInTheDocument()
    expect(within(first).getByText(recs[0].score.toFixed(3))).toBeInTheDocument()
    expect(within(first).getByText(/Human approval required/)).toBeInTheDocument()
    expect(within(first).getAllByText(recs[0].runbook_refs[0], { exact: false })[0]).toBeInTheDocument()
    expect(screen.getAllByRole('article')).toHaveLength(recs.length)
  })

  it('flags a recommendation that has no rollback', () => {
    const r = { ...fx().incident.recommendations[0], rollback: '' }
    renderAt(<RecommendationCard r={r} />)
    expect(screen.getByText('missing')).toBeInTheDocument()
  })
})

describe('Validation report', () => {
  it('shows the correction loop: initial rejection, then approval', async () => {
    const reports = fx().validation
    const user = userEvent.setup()
    renderAt(<ValidationTab reports={reports} />)
    const attempts = within(screen.getByRole('list', { name: 'Validation attempts' })).getAllByRole('button')
    expect(attempts).toHaveLength(2)
    expect(attempts[0]).toHaveTextContent(/Initial validation/)
    expect(attempts[1]).toHaveTextContent(/Correction 1/)
    await user.click(attempts[0])
    expect(screen.getByText('Feedback sent to Agent 3 for correction')).toBeInTheDocument()
    expect(screen.getAllByLabelText('blocking failure').length).toBeGreaterThan(0)
  })
})

describe('Approval workflow', () => {
  it('requires an approver name, then approves the chosen recommendation', async () => {
    const report = fx().incident
    const onChange = vi.fn().mockResolvedValue()
    api.approve.mockResolvedValue({})
    const user = userEvent.setup()
    renderAt(<RemediationTab report={report} onChange={onChange} />)

    await user.click(screen.getAllByRole('button', { name: 'Approve' })[0])
    await user.click(screen.getByRole('button', { name: 'Confirm approval' }))
    expect(api.approve).not.toHaveBeenCalled()
    expect(screen.getByRole('alert')).toHaveTextContent(/name/i)

    await user.type(screen.getByLabelText('Approving engineer'), 'alice.sre')
    await user.click(screen.getByRole('button', { name: 'Confirm approval' }))
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith(report.incident.id, report.recommendations[0].recommendation_id, 'alice.sre', null))
    expect(onChange).toHaveBeenCalled()
  })

  it('requires a reason to reject', async () => {
    const report = fx().incident
    api.reject.mockResolvedValue({})
    localStorage.setItem('resolveiq.approver', 'bob')
    const user = userEvent.setup()
    renderAt(<RemediationTab report={report} onChange={vi.fn().mockResolvedValue()} />)
    await user.click(screen.getAllByRole('button', { name: 'Reject' })[0])
    await user.click(screen.getByRole('button', { name: 'Confirm rejection' }))
    expect(api.reject).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText('Rejection reason'), 'Change freeze')
    await user.click(screen.getByRole('button', { name: 'Confirm rejection' }))
    await waitFor(() => expect(api.reject).toHaveBeenCalledWith(report.incident.id, report.recommendations[0].recommendation_id, 'bob', 'Change freeze'))
  })

  it('offers Execute simulation only after approval', () => {
    const report = fx().incident
    report.incident.status = 'AWAITING_APPROVAL'
    report.recommendations[0].remediation = { id: 7, status: 'APPROVED', approved_by: 'alice.sre', approved_at: new Date().toISOString(), execution_log: [] }
    renderAt(<RemediationTab report={report} onChange={vi.fn()} />)
    expect(screen.getByRole('button', { name: /Execute simulation/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Verify health/ })).not.toBeInTheDocument()
  })
})

describe('Hindsight memory', () => {
  const memory = {
    memory_backend: 'hindsight', retrieval_mode: 'semantic+structured', degraded: false, notes: [],
    action_stats: {}, similar_incidents: [],
    reflection: 'Increasing the DB pool worked before (INC-102); restarting did not (INC-101).',
  }

  it('shows the backend and the advisory Hindsight reflection', () => {
    renderAt(<MemoryTab memory={memory} analyzed />)
    expect(screen.getByText('Memory: Hindsight')).toBeInTheDocument()
    expect(screen.getByText('Hindsight reflection')).toBeInTheDocument()
    expect(screen.getByText(/INC-102/)).toBeInTheDocument()
    expect(screen.getByText(/not used for ranking/)).toBeInTheDocument()
  })

  it('explains a failed reflection without hiding the rest of memory', () => {
    renderAt(<MemoryTab memory={{ ...memory, reflection: null, reflection_error: 'TimeoutError' }} analyzed />)
    expect(screen.getByText(/could not reflect this time \(TimeoutError\)/)).toBeInTheDocument()
    expect(screen.getByText('How verified history influences ranking')).toBeInTheDocument()
  })
})
