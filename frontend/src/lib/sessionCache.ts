import type { User } from '../types/user'

/**
 * Last-known signed-in user, kept in localStorage so a page reload can
 * render the signed-in shell instantly instead of sitting on a spinner
 * while /auth/me waits for a cold free-tier server to wake.
 *
 * This is a display hint only — the session cookie stays the authority.
 * The snapshot holds the same profile fields the header already shows
 * (name, email, university); it carries no credential and grants nothing:
 * AuthProvider still verifies with /auth/me on every load and signs the
 * user out the moment the server says the session is gone.
 */
export const USER_SNAPSHOT_KEY = 'offerflow:user-snapshot'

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

export function loadUserSnapshot(storage: StorageLike | null = defaultStorage()): User | null {
  if (!storage) return null
  try {
    const raw = storage.getItem(USER_SNAPSHOT_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<User>
    // A malformed or stale-shape snapshot is worse than none: the shell
    // would render with missing fields. Require the identity basics.
    if (
      typeof parsed.id !== 'number' ||
      typeof parsed.email !== 'string' ||
      typeof parsed.full_name !== 'string'
    ) {
      return null
    }
    return parsed as User
  } catch {
    return null
  }
}

export function saveUserSnapshot(user: User, storage: StorageLike | null = defaultStorage()): void {
  if (!storage) return
  try {
    storage.setItem(USER_SNAPSHOT_KEY, JSON.stringify(user))
  } catch {
    // Storage full/blocked: the snapshot is an optimization, never fatal.
  }
}

export function clearUserSnapshot(storage: StorageLike | null = defaultStorage()): void {
  if (!storage) return
  try {
    storage.removeItem(USER_SNAPSHOT_KEY)
  } catch {
    // Nothing to clear if storage itself is unavailable.
  }
}
