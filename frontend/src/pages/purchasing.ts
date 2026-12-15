import type * as api from '../api'

/** Gedeelde hulpjes voor Aankoop (lijst en dashboardtegels). */

export type Filter = 'all' | 'late' | 'week' | 'next' | 'unconfirmed' | 'nodate'

export const fmtDay = (d: string | null) => (d ? new Date(d + 'T00:00').toLocaleDateString('nl-BE', { day: '2-digit', month: '2-digit' }) : '–')
export const fmtQty = (n: number | null) => (n == null ? '' : n.toLocaleString('nl-BE', { maximumFractionDigits: 2 }))

export function addDays(iso: string, n: number) {
  const d = new Date(iso + 'T00:00')
  d.setDate(d.getDate() + n)
  return d.toISOString().slice(0, 10)
}

/** In welk blok een lijn valt: te laat, deze week, volgende week, later of zonder datum. */
export function bucketOf(x: api.OpenPoLine, data: api.PurchasingDashboard): string {
  if (!x.expected) return 'Zonder leverdatum'
  if (x.late) return 'Te laat'
  if (x.expected <= data.week_end) return `Deze week · tot ${fmtDay(data.week_end)}`
  if (x.expected <= addDays(data.week_end, 7)) return `Volgende week · ${fmtDay(addDays(data.week_end, 1))} – ${fmtDay(addDays(data.week_end, 7))}`
  return 'Later'
}

export function slotText(x: api.OpenPoLine) {
  const s = x.slots[0]
  return s ? `${new Date(s.day + 'T00:00').toLocaleDateString('nl-BE', { weekday: 'short', day: '2-digit', month: '2-digit' })} ${s.start}${s.status === 'aangekomen' ? ' · aangekomen' : ''}` : ''
}
