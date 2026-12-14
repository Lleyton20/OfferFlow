/// <reference types="node" />
// Node types are scoped to this test file (it reads public/ assets from disk);
// the app tsconfig intentionally only loads vite/client.
import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import {
  INSTALL_DISMISSED_KEY,
  applyServiceWorkerUpdate,
  dismissInstall,
  isInstallDismissed,
  registerServiceWorker,
  type UpdateRegistration,
} from './pwa'

function fakeRegistration(overrides: Partial<UpdateRegistration> = {}) {
  const listeners: Record<string, () => void> = {}
  const registration: UpdateRegistration = {
    waiting: null,
    installing: null,
    addEventListener: (type, listener) => {
      listeners[type] = listener
    },
    ...overrides,
  }
  return { registration, fire: (type: string) => listeners[type]?.() }
}

function fakeContainer(registration: UpdateRegistration, controller: unknown = {}) {
  const listeners: Record<string, () => void> = {}
  return {
    controller,
    register: vi.fn(async () => registration),
    addEventListener: (type: 'controllerchange', listener: () => void) => {
      listeners[type] = listener
    },
    fireControllerChange: () => listeners.controllerchange?.(),
  }
}

describe('registerServiceWorker', () => {
  it('does not register outside production', async () => {
    const { registration } = fakeRegistration()
    const container = fakeContainer(registration)
    await expect(
      registerServiceWorker({ isProduction: false, container }),
    ).resolves.toBeNull()
    expect(container.register).not.toHaveBeenCalled()
  })

  it('does not register when service workers are unsupported', async () => {
    await expect(
      registerServiceWorker({ isProduction: true, container: null }),
    ).resolves.toBeNull()
  })

  it('registers /sw.js at root scope in production', async () => {
    const { registration } = fakeRegistration()
    const container = fakeContainer(registration)
    await expect(
      registerServiceWorker({ isProduction: true, container, onUpdate: vi.fn() }),
    ).resolves.toBe(registration)
    expect(container.register).toHaveBeenCalledWith('/sw.js', { scope: '/' })
  })

  it('reports an already-waiting update only when a controller exists', async () => {
    const waiting = { postMessage: vi.fn() }
    const { registration } = fakeRegistration({ waiting })
    const onUpdate = vi.fn()
    await registerServiceWorker({
      isProduction: true,
      container: fakeContainer(registration, {}),
      onUpdate,
    })
    expect(onUpdate).toHaveBeenCalledWith(registration)

    onUpdate.mockClear()
    await registerServiceWorker({
      isProduction: true,
      container: fakeContainer(registration, null),
      onUpdate,
    })
    expect(onUpdate).not.toHaveBeenCalled()
  })

  it('reports an update when the installing worker reaches installed', async () => {
    let stateChange: (() => void) | undefined
    const installing = {
      state: 'installing',
      addEventListener: (_type: 'statechange', listener: () => void) => {
        stateChange = listener
      },
    }
    const { registration, fire } = fakeRegistration({ installing })
    const onUpdate = vi.fn()
    await registerServiceWorker({
      isProduction: true,
      container: fakeContainer(registration),
      onUpdate,
    })
    fire('updatefound')
    expect(onUpdate).not.toHaveBeenCalled()
    installing.state = 'installed'
    stateChange?.()
    expect(onUpdate).toHaveBeenCalledWith(registration)
  })

  it('swallows registration failures', async () => {
    const container = {
      controller: null,
      register: vi.fn(async () => {
        throw new Error('blocked')
      }),
      addEventListener: vi.fn(),
    }
    await expect(
      registerServiceWorker({ isProduction: true, container }),
    ).resolves.toBeNull()
  })
})

describe('applyServiceWorkerUpdate', () => {
  it('asks the waiting worker to activate and reloads once on controllerchange', () => {
    const waiting = { postMessage: vi.fn() }
    const { registration } = fakeRegistration({ waiting })
    const container = fakeContainer(registration)
    const reload = vi.fn()
    applyServiceWorkerUpdate(registration, container, reload)
    expect(waiting.postMessage).toHaveBeenCalledWith({ type: 'SKIP_WAITING' })
    expect(reload).not.toHaveBeenCalled()
    container.fireControllerChange()
    container.fireControllerChange()
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('reloads directly when nothing is waiting', () => {
    const { registration } = fakeRegistration()
    const reload = vi.fn()
    applyServiceWorkerUpdate(registration, null, reload)
    expect(reload).toHaveBeenCalledTimes(1)
  })
})

describe('install dismissal', () => {
  it('persists and reads back the dismissal flag', () => {
    const store = new Map<string, string>()
    const storage = {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
    }
    expect(isInstallDismissed(storage)).toBe(false)
    dismissInstall(storage)
    expect(store.get(INSTALL_DISMISSED_KEY)).toBe('1')
    expect(isInstallDismissed(storage)).toBe(true)
  })

  it('tolerates storage that throws', () => {
    const storage = {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('denied')
      },
    }
    expect(isInstallDismissed(storage)).toBe(false)
    expect(() => dismissInstall(storage)).not.toThrow()
  })
})

const publicFile = (name: string) =>
  readFileSync(new URL(`../../public/${name}`, import.meta.url))

describe('manifest and icons', () => {
  const manifest = JSON.parse(publicFile('manifest.webmanifest').toString('utf8'))

  it('has the installability fields with brand colors', () => {
    expect(manifest.name).toBe('OfferFlow')
    expect(manifest.short_name).toBe('OfferFlow')
    expect(manifest.display).toBe('standalone')
    expect(manifest.start_url).toBe('/')
    expect(manifest.scope).toBe('/')
    expect(manifest.theme_color).toBe('#0f7a45')
    expect(manifest.background_color).toBe('#fafaf9')
  })

  it('ships 192 + 512 + maskable icons whose PNG size matches the manifest', () => {
    const byPurpose = manifest.icons.map(
      (icon: { sizes: string; purpose: string }) => `${icon.sizes} ${icon.purpose}`,
    )
    expect(byPurpose).toContain('192x192 any')
    expect(byPurpose).toContain('512x512 any')
    expect(byPurpose).toContain('512x512 maskable')

    for (const icon of manifest.icons) {
      const png = publicFile(icon.src.replace(/^\//, ''))
      // PNG signature, then IHDR width/height at bytes 16-24.
      expect([...png.subarray(0, 8)]).toEqual([137, 80, 78, 71, 13, 10, 26, 10])
      const [width, height] = icon.sizes.split('x').map(Number)
      expect(png.readUInt32BE(16)).toBe(width)
      expect(png.readUInt32BE(20)).toBe(height)
    }
    const apple = publicFile('icons/apple-touch-icon.png')
    expect(apple.readUInt32BE(16)).toBe(180)
  })
})

describe('service worker cache rules', () => {
  const sw = publicFile('sw.js').toString('utf8')

  it('never caches cross-origin or API requests', () => {
    expect(sw).toContain('url.origin !== self.location.origin')
    expect(sw).toContain("url.pathname.startsWith('/api/')")
    expect(sw).toContain("request.method !== 'GET'")
  })

  it('precaches the shell and cleans up old versioned caches', () => {
    for (const url of ['/index.html', '/offline.html', '/manifest.webmanifest']) {
      expect(sw).toContain(`'${url}'`)
    }
    expect(sw).toContain('CACHE_VERSION')
    expect(sw).toContain('caches.delete(key)')
    expect(sw).toContain('SKIP_WAITING')
  })
})
