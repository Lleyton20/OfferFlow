import type { Application } from '../types/application'

export interface DueItem {
  application: Application
  daysUntil: number
  label: string
}

const TERMINAL = new Set(['Offer', 'Rejected'])

/** Applications with a deadline in the next `windowDays` (overdue included), soonest first. */
export function dueSoon(
  applications: Application[],
  today: Date = new Date(),
  windowDays = 14,
): DueItem[] {
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  const items: DueItem[] = []
  for (const application of applications) {
    if (!application.deadline || TERMINAL.has(application.status)) continue
    const [y, m, d] = application.deadline.split('-').map(Number)
    if (!y || !m || !d) continue
    const due = new Date(y, m - 1, d)
    const daysUntil = Math.round((due.getTime() - start.getTime()) / 86_400_000)
    if (daysUntil > windowDays) continue
    const label =
      daysUntil < 0
        ? `${-daysUntil}d overdue`
        : daysUntil === 0
          ? 'Due today'
          : daysUntil === 1
            ? 'Due tomorrow'
            : `Due in ${daysUntil}d`
    items.push({ application, daysUntil, label })
  }
  return items.sort((a, b) => a.daysUntil - b.daysUntil)
}
