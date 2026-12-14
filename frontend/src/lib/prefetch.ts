/**
 * Warms lazy page chunks before the user clicks. Pages are code-split
 * (see App.tsx), so without this the first visit to each page pays a
 * chunk download on top of its data fetch. A hover/focus on a nav link
 * (or an idle moment after sign-in) starts the same dynamic import
 * React.lazy will later ask for; the module cache makes the real
 * navigation instant.
 */

const PAGE_IMPORTERS: Record<string, () => Promise<unknown>> = {
  '/dashboard': () => import('../pages/DashboardPage'),
  '/discover': () => import('../pages/DiscoverPage'),
  '/flow': () => import('../pages/FlowPage'),
  '/intelligence': () => import('../pages/IntelligencePage'),
  '/live': () => import('../pages/LivePage'),
  '/truth': () => import('../pages/TruthPage'),
  '/prep': () => import('../pages/PrepPage'),
  '/referrals': () => import('../pages/ReferralsPage'),
  '/outcomes': () => import('../pages/OutcomesPage'),
  '/sync': () => import('../pages/SyncPage'),
  '/roadmaps': () => import('../pages/RoadmapsPage'),
  '/community': () => import('../pages/CommunityPage'),
  '/housing': () => import('../pages/HousingPage'),
  '/history': () => import('../pages/HistoryPage'),
  '/resumes': () => import('../pages/ResumesPage'),
  '/contacts': () => import('../pages/ContactsPage'),
  '/interviews': () => import('../pages/InterviewPrepPage'),
  '/assistant': () => import('../pages/AssistantPage'),
  '/analytics': () => import('../pages/AnalyticsPage'),
  '/settings': () => import('../pages/SettingsPage'),
}

const started = new Set<string>()

export function prefetchRoute(path: string): void {
  const importer = PAGE_IMPORTERS[path]
  if (!importer || started.has(path)) return
  started.add(path)
  // Fire and forget: a failed prefetch (offline, stale deploy) must never
  // surface — the real navigation will retry the import on its own.
  void importer().catch(() => {
    started.delete(path)
  })
}

/** Prefetch the pages a signed-in user is most likely to open next. */
export function prefetchCoreRoutes(): void {
  prefetchRoute('/dashboard')
  prefetchRoute('/discover')
  prefetchRoute('/flow')
}
