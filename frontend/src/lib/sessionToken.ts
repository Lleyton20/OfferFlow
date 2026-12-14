/**
 * Session-token fallback for browsers that block the cross-site session
 * cookie (iOS Safari's cross-site tracking prevention, in-app webviews):
 * the API hands the token to the client at login (see backend
 * schemas.SessionRead), we keep it here, and apiFetch sends it as a
 * Bearer credential when present.
 *
 * Trade-off, stated plainly: unlike the HttpOnly cookie, a stored token
 * is readable by page scripts, so it leans on the app having no XSS.
 * The cookie remains the primary credential wherever it works; this
 * exists because on phones the cookie often never arrives at all, and a
 * signed-out-forever app is the worse failure. Same token, same 7-day
 * expiry as the cookie; cleared on sign-out and session expiry.
 */
export const SESSION_TOKEN_KEY = 'offerflow:session-token'

export interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

function defaultStorage(): StorageLike | null {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

export function loadSessionToken(storage: StorageLike | null = defaultStorage()): string | null {
  if (!storage) return null
  try {
    return storage.getItem(SESSION_TOKEN_KEY)
  } catch {
    return null
  }
}

export function saveSessionToken(token: string, storage: StorageLike | null = defaultStorage()): void {
  if (!storage) return
  try {
    storage.setItem(SESSION_TOKEN_KEY, token)
  } catch {
    // Storage blocked: cookie-only auth, exactly as before this fallback.
  }
}

export function clearSessionToken(storage: StorageLike | null = defaultStorage()): void {
  if (!storage) return
  try {
    storage.removeItem(SESSION_TOKEN_KEY)
  } catch {
    // Nothing to clear if storage itself is unavailable.
  }
}
