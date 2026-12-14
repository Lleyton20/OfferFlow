import { AnimatePresence } from 'motion/react'
import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AppShellSkeleton } from './components/AppShellSkeleton'
import { GuestRoute } from './components/GuestRoute'
import { WakeNotice } from './components/WakeNotice'
import { PageFade } from './components/PageFade'
import { ProtectedRoute } from './components/ProtectedRoute'
import { ForgotPasswordPage } from './pages/ForgotPasswordPage'
import { LandingPage } from './pages/LandingPage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { ResetPasswordPage } from './pages/ResetPasswordPage'

// Signed-in pages load on demand so the landing and sign-in pages stay light.
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })))
const AssistantPage = lazy(() => import('./pages/AssistantPage').then((m) => ({ default: m.AssistantPage })))
const ContactsPage = lazy(() => import('./pages/ContactsPage').then((m) => ({ default: m.ContactsPage })))
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const DiscoverPage = lazy(() => import('./pages/DiscoverPage').then((m) => ({ default: m.DiscoverPage })))
const FlowPage = lazy(() => import('./pages/FlowPage').then((m) => ({ default: m.FlowPage })))
const HistoryPage = lazy(() => import('./pages/HistoryPage').then((m) => ({ default: m.HistoryPage })))
const InterviewPrepPage = lazy(() => import('./pages/InterviewPrepPage').then((m) => ({ default: m.InterviewPrepPage })))
const CommunityPage = lazy(() => import('./pages/CommunityPage').then((m) => ({ default: m.CommunityPage })))
const HousingPage = lazy(() => import('./pages/HousingPage').then((m) => ({ default: m.HousingPage })))
const ResumesPage = lazy(() => import('./pages/ResumesPage').then((m) => ({ default: m.ResumesPage })))
const RoadmapsPage = lazy(() => import('./pages/RoadmapsPage').then((m) => ({ default: m.RoadmapsPage })))
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })))
const IntelligencePage = lazy(() => import('./pages/IntelligencePage').then((m) => ({ default: m.IntelligencePage })))
const LivePage = lazy(() => import('./pages/LivePage').then((m) => ({ default: m.LivePage })))
const TruthPage = lazy(() => import('./pages/TruthPage').then((m) => ({ default: m.TruthPage })))
const PrepPage = lazy(() => import('./pages/PrepPage').then((m) => ({ default: m.PrepPage })))
const ReferralsPage = lazy(() => import('./pages/ReferralsPage').then((m) => ({ default: m.ReferralsPage })))
const OutcomesPage = lazy(() => import('./pages/OutcomesPage').then((m) => ({ default: m.OutcomesPage })))
const SyncPage = lazy(() => import('./pages/SyncPage').then((m) => ({ default: m.SyncPage })))

function App() {
  const location = useLocation()

  return (
    <>
    <WakeNotice />
    <Suspense fallback={<AppShellSkeleton />}>
    <AnimatePresence mode="wait" initial={false}>
      <Routes location={location} key={location.pathname}>
        <Route
          path="/"
          element={
            <GuestRoute>
              <PageFade>
                <LandingPage />
              </PageFade>
            </GuestRoute>
          }
        />
        <Route
          path="/login"
          element={
            <GuestRoute>
              <PageFade>
                <LoginPage />
              </PageFade>
            </GuestRoute>
          }
        />
        <Route
          path="/register"
          element={
            <GuestRoute>
              <PageFade>
                <RegisterPage />
              </PageFade>
            </GuestRoute>
          }
        />
        <Route
          path="/forgot-password"
          element={
            <PageFade>
              <ForgotPasswordPage />
            </PageFade>
          }
        />
        <Route
          path="/reset-password"
          element={
            <PageFade>
              <ResetPasswordPage />
            </PageFade>
          }
        />
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <PageFade>
                <DashboardPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/history"
          element={
            <ProtectedRoute>
              <PageFade>
                <HistoryPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/resumes"
          element={
            <ProtectedRoute>
              <PageFade>
                <ResumesPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/contacts"
          element={
            <ProtectedRoute>
              <PageFade>
                <ContactsPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/interviews"
          element={
            <ProtectedRoute>
              <PageFade>
                <InterviewPrepPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/assistant"
          element={
            <ProtectedRoute>
              <PageFade>
                <AssistantPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/analytics"
          element={
            <ProtectedRoute>
              <PageFade>
                <AnalyticsPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/discover"
          element={
            <ProtectedRoute>
              <PageFade>
                <DiscoverPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/flow"
          element={
            <ProtectedRoute>
              <PageFade>
                <FlowPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/roadmaps"
          element={
            <ProtectedRoute>
              <PageFade>
                <RoadmapsPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/community"
          element={
            <ProtectedRoute>
              <PageFade>
                <CommunityPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/housing"
          element={
            <ProtectedRoute>
              <PageFade>
                <HousingPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/intelligence"
          element={
            <ProtectedRoute>
              <PageFade>
                <IntelligencePage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/live"
          element={
            <ProtectedRoute>
              <PageFade>
                <LivePage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/truth"
          element={
            <ProtectedRoute>
              <PageFade>
                <TruthPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/truth/:company"
          element={
            <ProtectedRoute>
              <PageFade>
                <TruthPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/prep"
          element={
            <ProtectedRoute>
              <PageFade>
                <PrepPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/referrals"
          element={
            <ProtectedRoute>
              <PageFade>
                <ReferralsPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/settings"
          element={
            <ProtectedRoute>
              <PageFade>
                <SettingsPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/sync"
          element={
            <ProtectedRoute>
              <PageFade>
                <SyncPage />
              </PageFade>
            </ProtectedRoute>
          }
        />
        <Route
          path="/outcomes"
          element={
            <PageFade>
              <OutcomesPage />
            </PageFade>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AnimatePresence>
    </Suspense>
    </>
  )
}

export default App
