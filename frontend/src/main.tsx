import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'motion/react'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.tsx'
import { PwaPrompt } from './components/PwaPrompt'
import { ToastProvider } from './components/Toast'
import { AuthProvider } from './context/AuthContext'
import { ApiError } from './api/client'
import './index.css'
import { registerServiceWorker } from './lib/pwa'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Stale-while-revalidate: pages render instantly from cache on
      // revisit and refresh in the background, instead of blanking to a
      // skeleton on every navigation (the previous default, staleTime 0,
      // refetched — and re-skeletoned — everything, every time).
      staleTime: 60_000,
      gcTime: 30 * 60_000,
      refetchOnWindowFocus: false,
      // The API client already rides out a cold-server wake-up for GETs;
      // query-level retries only need to cover ordinary transient failures.
      // Auth/permission failures will not fix themselves, so don't retry them.
      retry: (failureCount, error) => {
        const status = error instanceof ApiError ? error.status : 0
        if (status === 401 || status === 403 || status === 404) return false
        return failureCount < 2
      },
      retryDelay: (attempt) => Math.min(1_000 * 2 ** attempt, 8_000),
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <ToastProvider>
            <MotionConfig reducedMotion="user">
              <App />
              <PwaPrompt />
            </MotionConfig>
          </ToastProvider>
        </AuthProvider>
      </QueryClientProvider>
    </BrowserRouter>
  </StrictMode>,
)

// PWA: cache the static shell for install/offline (production only;
// registerServiceWorker no-ops in dev and where unsupported).
void registerServiceWorker()
