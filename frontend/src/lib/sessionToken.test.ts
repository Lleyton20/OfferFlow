import { describe, expect, it } from 'vitest'
import {
  SESSION_TOKEN_KEY,
  clearSessionToken,
  loadSessionToken,
  saveSessionToken,
  type StorageLike,
} from './sessionToken'

function memoryStorage(): StorageLike & { map: Map<string, string> } {
  const map = new Map<string, string>()
  return {
    map,
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => {
      map.set(k, v)
    },
    removeItem: (k) => {
      map.delete(k)
    },
  }
}

describe('session token fallback storage', () => {
  it('round-trips a saved token', () => {
    const storage = memoryStorage()
    saveSessionToken('jwt-abc', storage)
    expect(storage.map.get(SESSION_TOKEN_KEY)).toBe('jwt-abc')
    expect(loadSessionToken(storage)).toBe('jwt-abc')
  })

  it('returns null when no token was saved', () => {
    expect(loadSessionToken(memoryStorage())).toBeNull()
  })

  it('clears the token on sign-out', () => {
    const storage = memoryStorage()
    saveSessionToken('jwt-abc', storage)
    clearSessionToken(storage)
    expect(loadSessionToken(storage)).toBeNull()
  })

  it('tolerates unavailable storage', () => {
    expect(loadSessionToken(null)).toBeNull()
    expect(() => saveSessionToken('jwt-abc', null)).not.toThrow()
    expect(() => clearSessionToken(null)).not.toThrow()
  })
})
