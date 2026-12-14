import { describe, expect, it } from 'vitest'
import type { User } from '../types/user'
import {
  USER_SNAPSHOT_KEY,
  clearUserSnapshot,
  loadUserSnapshot,
  saveUserSnapshot,
  type StorageLike,
} from './sessionCache'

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

const user: User = {
  id: 7,
  email: 'lleyton@example.com',
  full_name: 'Lleyton Magama',
  birthday: null,
  university: 'Grambling State University',
  grad_year: 2027,
  job_keywords: ['swe'],
  digest_enabled: true,
  is_demo: false,
  created_at: '2026-12-01T00:00:00Z',
}

describe('user snapshot', () => {
  it('round-trips a saved user', () => {
    const storage = memoryStorage()
    saveUserSnapshot(user, storage)
    expect(loadUserSnapshot(storage)).toEqual(user)
  })

  it('returns null when nothing was saved', () => {
    expect(loadUserSnapshot(memoryStorage())).toBeNull()
  })

  it('returns null for corrupt JSON instead of throwing', () => {
    const storage = memoryStorage()
    storage.setItem(USER_SNAPSHOT_KEY, '{not json')
    expect(loadUserSnapshot(storage)).toBeNull()
  })

  it('returns null for a snapshot missing identity fields', () => {
    const storage = memoryStorage()
    storage.setItem(USER_SNAPSHOT_KEY, JSON.stringify({ id: 'x' }))
    expect(loadUserSnapshot(storage)).toBeNull()
  })

  it('clears the snapshot on sign-out', () => {
    const storage = memoryStorage()
    saveUserSnapshot(user, storage)
    clearUserSnapshot(storage)
    expect(loadUserSnapshot(storage)).toBeNull()
  })

  it('tolerates unavailable storage', () => {
    expect(loadUserSnapshot(null)).toBeNull()
    expect(() => saveUserSnapshot(user, null)).not.toThrow()
    expect(() => clearUserSnapshot(null)).not.toThrow()
  })
})
