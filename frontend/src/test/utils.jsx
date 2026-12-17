import { render } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import fixtures from './fixtures/api.json'

// Deep copy so a test can change a fixture without affecting the others.
export const fx = () => structuredClone(fixtures)

export function renderAt(ui, { path = '/', route = '/' } = {}) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <Routes>
        <Route path={path} element={ui} />
        <Route path="*" element={<div data-testid="navigated" />} />
      </Routes>
    </MemoryRouter>,
  )
}
