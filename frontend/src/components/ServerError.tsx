import { useAuth } from '../context/useAuth'

/** Shown when the session check cannot reach the backend — an honest error
 * with a retry, instead of an endless loading spinner. */
export function ServerError() {
  const { authError, retryAuth } = useAuth()
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-6">
      <div className="max-w-sm text-center">
        <h1 className="text-lg font-semibold text-ink">Can't reach OfferFlow right now</h1>
        <p className="mt-2 text-sm text-muted">
          {authError ?? 'The server did not respond.'} If the server was asleep it can
          take up to a minute to wake — retrying usually works.
        </p>
        <button
          onClick={retryAuth}
          className="mt-5 rounded-full bg-brand-600 px-5 py-2 text-sm font-medium text-white"
        >
          Try again
        </button>
      </div>
    </div>
  )
}
