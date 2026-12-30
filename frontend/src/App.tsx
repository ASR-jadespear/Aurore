import { BrowserRouter, Route, Routes } from 'react-router-dom'

import { ApplicationLayout } from '@/components/layout/application-layout'
import { DemoSessionProvider } from '@/features/demo/session-provider'
import { AssessmentPage } from '@/pages/assessment-page'
import { DashboardPage } from '@/pages/dashboard-page'
import { HistoryPage } from '@/pages/history-page'
import { NotFoundPage } from '@/pages/not-found-page'
import { PortalPage } from '@/pages/portal-page'
import { RecommendationsPage } from '@/pages/recommendations-page'

function App() {
  return (
    <BrowserRouter>
      <DemoSessionProvider>
        <Routes>
          <Route element={<ApplicationLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="assessment" element={<AssessmentPage />} />
            <Route path="recommendations" element={<RecommendationsPage />} />
            <Route path="history" element={<HistoryPage />} />
            <Route path="portal" element={<PortalPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Routes>
      </DemoSessionProvider>
    </BrowserRouter>
  )
}

export default App
