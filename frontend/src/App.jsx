import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import AgentsPage from './pages/AgentsPage'
import IncidentListPage from './pages/IncidentListPage'
import IncidentSubmitPage from './pages/IncidentSubmitPage'
import IncidentWorkspace from './pages/incident/IncidentWorkspace'
import MemoryPage from './pages/MemoryPage'
import OverviewPage from './pages/OverviewPage'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="incidents" element={<IncidentListPage />} />
        <Route path="incidents/new" element={<IncidentSubmitPage />} />
        <Route path="incidents/:id" element={<IncidentWorkspace />} />
        <Route path="memory" element={<MemoryPage />} />
        <Route path="agents" element={<AgentsPage />} />
        <Route path="*" element={<div className="text-ink-2">Page not found.</div>} />
      </Route>
    </Routes>
  )
}
