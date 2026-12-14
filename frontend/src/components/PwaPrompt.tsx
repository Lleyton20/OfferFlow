import { useEffect, useState } from 'react'
import {
  SW_UPDATE_EVENT,
  applyServiceWorkerUpdate,
  dismissInstall,
  isInstallDismissed,
  type BeforeInstallPromptEvent,
  type UpdateRegistration,
} from '../lib/pwa'

/**
 * Subtle bottom-left banner for the two PWA moments: a new version is
 * waiting (refresh to update) or the browser offers installation
 * (dismissal is remembered). Renders nothing otherwise.
 */
export function PwaPrompt() {
  const [update, setUpdate] = useState<UpdateRegistration | null>(null)
  const [installEvent, setInstallEvent] = useState<BeforeInstallPromptEvent | null>(null)

  useEffect(() => {
    const onUpdate = (event: Event) => {
      setUpdate((event as CustomEvent<UpdateRegistration>).detail)
    }
    const onBeforeInstall = (event: Event) => {
      // Keep Chromium's mini-infobar from appearing; offer install ourselves.
      event.preventDefault()
      if (!isInstallDismissed()) setInstallEvent(event as BeforeInstallPromptEvent)
    }
    const onInstalled = () => setInstallEvent(null)

    window.addEventListener(SW_UPDATE_EVENT, onUpdate)
    window.addEventListener('beforeinstallprompt', onBeforeInstall)
    window.addEventListener('appinstalled', onInstalled)
    return () => {
      window.removeEventListener(SW_UPDATE_EVENT, onUpdate)
      window.removeEventListener('beforeinstallprompt', onBeforeInstall)
      window.removeEventListener('appinstalled', onInstalled)
    }
  }, [])

  if (!update && !installEvent) return null

  const install = async () => {
    if (!installEvent) return
    await installEvent.prompt()
    const { outcome } = await installEvent.userChoice
    if (outcome === 'dismissed') dismissInstall()
    setInstallEvent(null)
  }

  return (
    <div
      className="fixed bottom-4 left-4 z-50 w-[calc(100vw-2rem)] max-w-sm rounded-xl border border-line bg-surface p-4 shadow-overlay"
      role="status"
    >
      {update ? (
        <>
          <p className="text-sm font-medium text-ink">A new version of OfferFlow is available.</p>
          <p className="mt-1 text-sm text-muted">Refresh to get the latest fixes and features.</p>
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => applyServiceWorkerUpdate(update)}
            >
              Refresh
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setUpdate(null)}>
              Later
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="text-sm font-medium text-ink">Install OfferFlow</p>
          <p className="mt-1 text-sm text-muted">
            Add it to your home screen for one-tap access to your applications and live openings.
          </p>
          <div className="mt-3 flex gap-2">
            <button type="button" className="btn btn-primary btn-sm" onClick={install}>
              Install
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                dismissInstall()
                setInstallEvent(null)
              }}
            >
              Not now
            </button>
          </div>
        </>
      )}
    </div>
  )
}
