import { Skeleton } from './Skeleton'

/**
 * Instant shell shown while the app decides who is signed in or a lazy
 * page chunk loads: header bar + content placeholders in the real layout,
 * so the screen is never a blank canvas or a lone spinner — and when the
 * real page lands, it lands in roughly the same shape.
 */
export function AppShellSkeleton({ label = 'Loading' }: { label?: string }) {
  return (
    <div className="min-h-screen bg-canvas" role="status" aria-label={label}>
      <div className="border-b border-line bg-surface/85">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Skeleton className="h-6 w-32" />
          <div className="hidden items-center gap-3 lg:flex">
            <Skeleton className="h-4 w-16" />
            <Skeleton className="h-4 w-16" />
            <Skeleton className="h-4 w-16" />
            <Skeleton className="h-4 w-16" />
          </div>
          <Skeleton className="h-7 w-7 rounded-full" />
        </div>
      </div>
      <main className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6">
        <div className="space-y-2">
          <Skeleton className="h-7 w-64" />
          <Skeleton className="h-4 w-96 max-w-full" />
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="card space-y-3 p-5">
              <Skeleton className="h-3 w-1/2" />
              <Skeleton className="h-8 w-1/3" />
              <Skeleton className="h-3 w-2/3" />
            </div>
          ))}
        </div>
        <div className="card space-y-3 p-5">
          <Skeleton className="h-4 w-1/4" />
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-5/6" />
          <Skeleton className="h-3 w-2/3" />
        </div>
      </main>
    </div>
  )
}
