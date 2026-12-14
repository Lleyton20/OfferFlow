/**
 * PWA plumbing: service-worker registration/update detection and the
 * install-prompt dismissal flag. Hand-rolled instead of vite-plugin-pwa:
 * the caching rules (static shell only, never the API) fit in one small
 * public/sw.js, and this keeps the dependency list unchanged.
 */

/** Fired on window with the waiting registration in `detail` when an update is ready. */
export const SW_UPDATE_EVENT = 'offerflow:sw-update'

export const INSTALL_DISMISSED_KEY = 'offerflow:install-dismissed'

/** The slice of ServiceWorkerRegistration the update flow needs (testable). */
export interface UpdateRegistration {
  waiting: { postMessage: (message: unknown) => void } | null
  installing: {
    state: string
    addEventListener: (type: 'statechange', listener: () => void) => void
  } | null
  addEventListener: (type: 'updatefound', listener: () => void) => void
}

interface ServiceWorkerContainerLike {
  controller: unknown
  register: (scriptURL: string, options?: { scope: string }) => Promise<UpdateRegistration>
  addEventListener: (type: 'controllerchange', listener: () => void) => void
}

export interface RegisterOptions {
  /** Defaults to import.meta.env.PROD — never register in dev. */
  isProduction?: boolean
  /** Defaults to navigator.serviceWorker when available. */
  container?: ServiceWorkerContainerLike | null
  /** Defaults to dispatching SW_UPDATE_EVENT on window for PwaPrompt. */
  onUpdate?: (registration: UpdateRegistration) => void
}

function defaultOnUpdate(registration: UpdateRegistration) {
  window.dispatchEvent(new CustomEvent(SW_UPDATE_EVENT, { detail: registration }))
}

/**
 * Register /sw.js and report when a new version is installed and waiting.
 * Resolves to the registration, or null when PWA is unavailable/disabled.
 * Registration failure is non-fatal: the app works the same without it.
 */
export async function registerServiceWorker(
  options: RegisterOptions = {},
): Promise<UpdateRegistration | null> {
  const isProduction = options.isProduction ?? import.meta.env.PROD
  const container =
    options.container !== undefined
      ? options.container
      : 'serviceWorker' in navigator
        ? (navigator.serviceWorker as unknown as ServiceWorkerContainerLike)
        : null
  if (!isProduction || !container) return null

  const onUpdate = options.onUpdate ?? defaultOnUpdate
  try {
    const registration = await container.register('/sw.js', { scope: '/' })

    // An update downloaded on a previous visit may already be waiting.
    if (registration.waiting && container.controller) onUpdate(registration)

    registration.addEventListener('updatefound', () => {
      const installing = registration.installing
      if (!installing) return
      installing.addEventListener('statechange', () => {
        // 'installed' with an existing controller means this is an update,
        // not the first install (which needs no prompt).
        if (installing.state === 'installed' && container.controller) {
          onUpdate(registration)
        }
      })
    })
    return registration
  } catch {
    return null
  }
}

/**
 * Activate the waiting worker and reload once it takes control, so the page
 * never runs a mix of old HTML and new assets.
 */
export function applyServiceWorkerUpdate(
  registration: UpdateRegistration,
  container: ServiceWorkerContainerLike | null =
    'serviceWorker' in navigator
      ? (navigator.serviceWorker as unknown as ServiceWorkerContainerLike)
      : null,
  reload: () => void = () => window.location.reload(),
): void {
  if (!registration.waiting) {
    reload()
    return
  }
  let reloading = false
  container?.addEventListener('controllerchange', () => {
    if (reloading) return
    reloading = true
    reload()
  })
  registration.waiting.postMessage({ type: 'SKIP_WAITING' })
}

interface StorageLike {
  getItem: (key: string) => string | null
  setItem: (key: string, value: string) => void
}

export function isInstallDismissed(storage: StorageLike = window.localStorage): boolean {
  try {
    return storage.getItem(INSTALL_DISMISSED_KEY) === '1'
  } catch {
    return false
  }
}

export function dismissInstall(storage: StorageLike = window.localStorage): void {
  try {
    storage.setItem(INSTALL_DISMISSED_KEY, '1')
  } catch {
    // Private-mode storage failures just mean the prompt may reappear.
  }
}

/** Chromium's install event; not in the standard TS DOM lib yet. */
export interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}
