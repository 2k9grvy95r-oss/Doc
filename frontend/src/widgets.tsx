/**
 * Tegels en blokken voor de dashboards.
 *
 * Elke afdeling heeft een eigen dashboard (/afdeling/<afdeling>) met al haar tegels. Met de ster zet
 * je een tegel op je eigen dashboard (/dashboard), waar je ze ook kan verplaatsen of weghalen.
 *
 * Een nieuwe tegel toevoegen: een item in WIDGETS met een unieke id, de afdeling, de grootte
 * ('tegel' = één kolom met een kerncijfer, 'blok' = twee kolommen met een lijst) en wie ze mag zien.
 */
import { useEffect, useState, useSyncExternalStore, type HTMLAttributes, type ReactNode } from 'react'
import * as api from './api'
import Icon from './Icon'
import { go } from './nav'
import { errorText, formatDate } from './pages/util'
import { addDays, fmtDay, fmtQty, slotText } from './pages/purchasing'

export type DeptKey = 'aankoop' | 'boekhouding' | 'productie' | 'magazijn' | 'kwaliteit'
export const DEPARTMENTS: { key: DeptKey; label: string }[] = [
  { key: 'aankoop', label: 'Aankoop' },
  { key: 'boekhouding', label: 'Boekhouding' },
  { key: 'productie', label: 'Productie' },
  { key: 'magazijn', label: 'Magazijn' },
  { key: 'kwaliteit', label: 'Kwaliteit' },
]

type Ctx = { features: api.Features; user: api.User }
export type WidgetDef = {
  id: string
  dept: DeptKey
  title: string
  size: 'tegel' | 'blok'
  /** Adres dat opent als je op de titel klikt. */
  open?: string
  allowed: (c: Ctx) => boolean
  Body: () => ReactNode
}

// ---------- gedeelde gegevens: één keer laden per minuut, ook als meerdere tegels ze tonen ----------

const cache = new Map<string, { at: number; promise: Promise<unknown> }>()
function useData<T>(key: string, load: () => Promise<T>): { data: T | null; error: string } {
  const [state, setState] = useState<{ data: T | null; error: string }>({ data: null, error: '' })
  useEffect(() => {
    let hit = cache.get(key)
    if (!hit || Date.now() - hit.at > 60_000) {
      hit = { at: Date.now(), promise: load() }
      cache.set(key, hit)
      hit.promise.catch(() => cache.delete(key))
    }
    let alive = true
    ;(hit.promise as Promise<T>).then(
      (data) => alive && setState({ data, error: '' }),
      (err) => alive && setState({ data: null, error: errorText(err, 'Laden mislukt') }),
    )
    return () => {
      alive = false
    }
    // load hoort bij de sleutel; enkel de sleutel telt
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return state
}

const today = () => new Date().toISOString().slice(0, 10)
const euro = (n: number | null | undefined) => (n == null ? '–' : n.toLocaleString('nl-BE', { style: 'currency', currency: 'EUR' }))
const nr = (n: number) => n.toLocaleString('nl-BE')

function Loading({ error }: { error: string }) {
  return error ? <p className="error small">{error}</p> : <p className="muted small">Laden…</p>
}

function Figure({ value, note, tone }: { value: ReactNode; note?: ReactNode; tone?: 'red' | 'amber' }) {
  return (
    <>
      <span className={`big ${tone ?? ''}`}>{value}</span>
      {note && <span className="muted small">{note}</span>}
    </>
  )
}

// ---------- Boekhouding ----------

const useMine = () => useData('facturen-mijn', api.myInvoices)
const useOverview = () => useData('facturen-overzicht', () => api.invoiceOverview('', ''))

function MyInvoiceList() {
  const { data, error } = useMine()
  if (!data) return <Loading error={error} />
  if (!data.invoices.length) return <p className="muted small">Geen facturen die op jou wachten.</p>
  return (
    <table className="w-list">
      <tbody>
        {data.invoices.slice(0, 8).map((x) => (
          <tr key={x.id} onClick={() => go(`/facturen/goedkeuren/${x.id}`)}>
            <td>{x.supplier_name || x.supplier_num}</td>
            <td className="muted">{x.invoice_number}</td>
            <td className="num">{euro(x.total_excl)}</td>
            <td>
              <span className={`badge ${x.status === 'op_wacht' ? 'vraag' : x.differences ? 'voorwaardelijk' : 'voldaan'}`}>
                {x.status === 'op_wacht' ? 'Op wacht' : x.differences ? `${x.differences} verschil` : 'Klopt'}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------- Aankoop ----------

const usePurchasing = () => useData('aankoop', api.getPurchasing)

function ExpectedDeliveries() {
  const { data, error } = usePurchasing()
  if (!data) return <Loading error={error} />
  const until = addDays(data.today, 14)
  const rows = data.lines.filter((x) => x.expected && x.expected <= until)
  if (!rows.length) return <p className="muted small">Niets verwacht de komende 14 dagen.</p>
  return (
    <table className="w-list">
      <tbody>
        {rows.slice(0, 10).map((x) => (
          <tr key={`${x.po_num}-${x.line}`} onClick={() => go(`/aankooporders?leverancier=${encodeURIComponent(x.supplier_num || x.supplier_name)}`)}>
            <td className={'nowrap' + (x.late ? ' err-text' : '')}>{fmtDay(x.expected)}</td>
            <td>
              <strong>{x.po_num}</strong> · {x.supplier_name}
              <div className="muted small">
                {x.item_num} {x.description}
              </div>
            </td>
            <td className="num nowrap">
              {fmtQty(x.open_qty)} <span className="muted small">{x.unit}</span>
            </td>
            <td>
              {x.late ? (
                <span className="badge niet_voldaan">Te laat</span>
              ) : x.slots.length ? (
                <span className="badge voldaan">Slot {slotText(x)}</span>
              ) : x.confirmed_date ? (
                <span className="badge vraag">Bevestigd</span>
              ) : (
                <span className="badge voorwaardelijk">Niet bevestigd</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function OpenPerSupplier() {
  const { data, error } = usePurchasing()
  if (!data) return <Loading error={error} />
  const per = new Map<string, { key: string; name: string; orders: Set<string>; late: Set<string> }>()
  for (const x of data.lines) {
    const key = x.supplier_num || x.supplier_name
    const e = per.get(key) ?? { key, name: x.supplier_name || x.supplier_num, orders: new Set(), late: new Set() }
    e.orders.add(x.po_num)
    if (x.late) e.late.add(x.po_num)
    per.set(key, e)
  }
  const rows = [...per.values()].sort((a, b) => b.late.size - a.late.size || b.orders.size - a.orders.size)
  if (!rows.length) return <p className="muted small">Geen open bestelbonnen.</p>
  return (
    <table className="w-list">
      <thead>
        <tr>
          <th>Leverancier</th>
          <th className="num">Open bestelbonnen</th>
          <th className="num">Te laat</th>
        </tr>
      </thead>
      <tbody>
        {rows.slice(0, 10).map((r) => (
          <tr key={r.key} onClick={() => go(`/aankooporders?leverancier=${encodeURIComponent(r.key)}`)}>
            <td>{r.name}</td>
            <td className="num">{r.orders.size}</td>
            <td className={'num' + (r.late.size ? ' err-text' : '')}>{r.late.size}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------- Productie ----------

const useProduction = () => useData('productie', () => api.getProductionPlanning(14))

function LateOrders() {
  const { data, error } = useProduction()
  if (!data) return <Loading error={error} />
  const late = data.orders.filter((o) => o.late)
  if (!late.length) return <p className="muted small">Geen achterstand.</p>
  return (
    <table className="w-list">
      <tbody>
        {late.slice(0, 8).map((o) => (
          <tr key={o.order_num} className="static">
            <td className="nowrap">{o.order_num}</td>
            <td>
              {o.item_num} <span className="muted">{o.description}</span>
            </td>
            <td className="nowrap err-text">{formatDate(o.plan_date)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------- Magazijn ----------

const useToday = () => useData(`leveringen-${today()}`, () => api.dayPlan(today()))
const DELIVERY_STATUS: Record<api.DeliveryStatus, string> = { gepland: 'Gepland', aangekomen: 'Aangekomen', gelost: 'Gelost', no_show: 'No-show', geannuleerd: 'Geannuleerd' }
const DELIVERY_BADGE: Record<api.DeliveryStatus, string> = { gepland: '', aangekomen: 'vraag', gelost: 'voldaan', no_show: 'niet_voldaan', geannuleerd: '' }

function DeliveriesToday() {
  const { data, error } = useToday()
  if (!data) return <Loading error={error} />
  const rows = data.deliveries.filter((d) => d.status !== 'geannuleerd').sort((a, b) => a.start.localeCompare(b.start))
  if (!rows.length) return <p className="muted small">{data.closed ? `Gesloten: ${data.closed}` : 'Geen leveringen vandaag.'}</p>
  return (
    <table className="w-list">
      <tbody>
        {rows.slice(0, 10).map((d) => (
          <tr key={d.id} onClick={() => go('/leveringen')}>
            <td className="nowrap">{d.start}</td>
            <td>{d.supplier_name}</td>
            <td className="muted nowrap">{d.gate}</td>
            <td className="num">{d.pallets} pal</td>
            <td>
              <span className={`badge ${DELIVERY_BADGE[d.status]}`}>{DELIVERY_STATUS[d.status]}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ---------- Kwaliteit ----------

const useQuality = () => useData('kwaliteit', () => api.getDashboard())

function csv(rows: string[][]): string {
  return rows.map((r) => r.map((c) => `"${c.replace(/"/g, '""')}"`).join(';')).join('\r\n')
}

function GroupItems({ group, onClose }: { group: api.GroupCount; onClose: () => void }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.itemsWithoutDoc>> | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api.itemsWithoutDoc(group.code).then(setData, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [group.code])

  function exportCsv() {
    if (!data) return
    const body = csv([['Artikel', 'Omschrijving', 'Artikelgroep'], ...data.items.map((i) => [i.item_num, i.description, group.code])])
    const url = URL.createObjectURL(new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `Zonder DoC - ${group.code || 'zonder groep'}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="stack w-sub">
      <div className="row spread">
        <strong>{group.name || group.code || 'Zonder artikelgroep'} · zonder DoC</strong>
        <div className="buttons">
          <button className="secondary" onClick={exportCsv} disabled={!data}>
            Excel
          </button>
          <button className="link" onClick={onClose}>
            Sluiten
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted small">Laden…</p>}
      {data && (
        <div className="picker-list">
          <table>
            <tbody>
              {data.items.map((i) => (
                <tr key={i.item_num} className="static">
                  <td className="nowrap">{i.item_num}</td>
                  <td>{i.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function GroupsWithoutDoc() {
  const { data, error } = useQuality()
  const [open, setOpen] = useState<api.GroupCount | null>(null)
  const z = data?.zonder_doc
  if (!z) return <Loading error={error} />
  if ('error' in z) return <p className="error small">{z.error}</p>
  const max = Math.max(1, ...z.groups.map((g) => g.total))
  return (
    <div className="stack">
      <table className="groups w-list">
        <thead>
          <tr>
            <th>Artikelgroep</th>
            <th className="num">Zonder DoC</th>
            <th className="num">Totaal</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {z.groups.slice(0, 12).map((g) => (
            <tr key={g.code} className={open?.code === g.code ? 'active' : ''} onClick={() => setOpen(open?.code === g.code ? null : g)}>
              <td>{g.name || g.code || <span className="muted">Zonder artikelgroep</span>}</td>
              <td className="num">{nr(g.without)}</td>
              <td className="num">{nr(g.total)}</td>
              <td className="barcell">
                <div className="bar" style={{ width: `${(g.total / max) * 100}%` }}>
                  <span style={{ width: `${(g.without / Math.max(1, g.total)) * 100}%` }} />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {open && <GroupItems key={open.code} group={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

// ---------- alle tegels ----------

export const WIDGETS: WidgetDef[] = [
  // Boekhouding: goedkeurders (functie Facturen) en inboekers (afdeling Boekhouding)
  {
    id: 'fact_te_keuren', dept: 'boekhouding', title: 'Te goedkeuren facturen', size: 'tegel', open: '/facturen/goedkeuren',
    allowed: (c) => !!c.features.facturen,
    Body: () => {
      const { data, error } = useMine()
      return data ? <Figure value={data.tiles.to_approve} tone={data.tiles.to_approve ? 'red' : undefined} note={`${data.tiles.with_difference} met verschil`} /> : <Loading error={error} />
    },
  },
  {
    id: 'fact_op_wacht', dept: 'boekhouding', title: 'Mijn facturen op wacht', size: 'tegel', open: '/facturen/goedkeuren',
    allowed: (c) => !!c.features.facturen,
    Body: () => {
      const { data, error } = useMine()
      return data ? <Figure value={data.tiles.on_hold} tone={data.tiles.on_hold ? 'amber' : undefined} note="niet betalen" /> : <Loading error={error} />
    },
  },
  { id: 'fact_mijn_lijst', dept: 'boekhouding', title: 'Facturen die op mij wachten', size: 'blok', open: '/facturen/goedkeuren', allowed: (c) => !!c.features.facturen, Body: MyInvoiceList },
  {
    id: 'fact_in_te_boeken', dept: 'boekhouding', title: 'In te boeken', size: 'tegel', open: '/facturen/inboeken',
    allowed: (c) => !!c.features.afd_boekhouding,
    Body: () => {
      const { data, error } = useOverview()
      return data ? <Figure value={data.tiles.to_book} note={euro(data.tiles.to_book_amount)} /> : <Loading error={error} />
    },
  },
  {
    id: 'fact_niet_herkend', dept: 'boekhouding', title: 'Niet herkende facturen', size: 'tegel', open: '/facturen/inboeken',
    allowed: (c) => !!c.features.afd_boekhouding,
    Body: () => {
      const { data, error } = useOverview()
      return data ? (
        <Figure value={data.tiles.unrecognised} tone={data.tiles.unrecognised ? 'amber' : undefined} note={`${data.tiles.no_approver} zonder goedkeurder`} />
      ) : (
        <Loading error={error} />
      )
    },
  },
  {
    id: 'fact_per_goedkeurder', dept: 'boekhouding', title: 'Wachten op goedkeuring', size: 'blok', open: '/facturen/inboeken',
    allowed: (c) => !!c.features.afd_boekhouding,
    Body: () => {
      const { data, error } = useOverview()
      if (!data) return <Loading error={error} />
      if (!data.waiting_per_approver.length) return <p className="muted small">Niemand heeft nog facturen open staan.</p>
      return (
        <table className="w-list">
          <tbody>
            {data.waiting_per_approver.map((w) => (
              <tr key={w.approver} className="static">
                <td>{w.approver}</td>
                <td className="num">{w.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )
    },
  },

  // Aankoop
  ...(
    [
      ['aank_open', 'Open bestelbonnen', 'orders', undefined, '', 'all'],
      ['aank_laat', 'Te laat', 'late', 'red', 'verwachte datum voorbij', 'late'],
      ['aank_week', 'Deze week verwacht', 'this_week', undefined, 'tot zondag', 'week'],
      ['aank_volgende', 'Volgende week', 'next_week', undefined, 'verwacht', 'next'],
      ['aank_onbevestigd', 'Niet bevestigd', 'unconfirmed', 'amber', 'geen bevestigde leverdatum', 'unconfirmed'],
    ] as const
  ).map(
    ([id, title, key, tone, note, filter]): WidgetDef => ({
      id, dept: 'aankoop', title, size: 'tegel', open: `/aankooporders?filter=${filter}`,
      allowed: (c) => !!c.features.afd_aankoop,
      Body: () => {
        const { data, error } = usePurchasing()
        if (!data) return <Loading error={error} />
        const t = data.tiles
        return <Figure value={t[key]} tone={t[key] ? tone : undefined} note={key === 'orders' ? `${nr(t.lines)} lijnen bij ${nr(t.suppliers)} leveranciers` : note} />
      },
    }),
  ),
  { id: 'aank_verwacht', dept: 'aankoop', title: 'Verwachte leveringen · komende 14 dagen', size: 'blok', open: '/aankooporders', allowed: (c) => !!c.features.afd_aankoop, Body: ExpectedDeliveries },
  { id: 'aank_leveranciers', dept: 'aankoop', title: 'Open per leverancier', size: 'blok', open: '/aankooporders', allowed: (c) => !!c.features.afd_aankoop, Body: OpenPerSupplier },

  // Productie
  ...(
    [
      ['prod_achterstand', 'Achterstand', 'late', 'red', 'orders over hun plandatum'],
      ['prod_vandaag', 'Gepland vandaag', 'today', undefined, 'productieorders'],
      ['prod_week', 'Nog deze week', 'this_week', undefined, 'niet afgewerkt'],
      ['prod_klaar', 'Vandaag afgewerkt', 'finished_today', undefined, 'productieorders'],
    ] as const
  ).map(
    ([id, title, key, tone, note]): WidgetDef => ({
      id, dept: 'productie', title, size: 'tegel', open: '/planning/overview',
      allowed: (c) => !!c.features.afd_productieplanning,
      Body: () => {
        const { data, error } = useProduction()
        return data ? <Figure value={data.tiles[key]} tone={data.tiles[key] ? tone : undefined} note={note} /> : <Loading error={error} />
      },
    }),
  ),
  { id: 'prod_achterstand_lijst', dept: 'productie', title: 'Orders met achterstand', size: 'blok', open: '/planning/overview', allowed: (c) => !!c.features.afd_productieplanning, Body: LateOrders },

  // Magazijn
  {
    id: 'mag_vandaag', dept: 'magazijn', title: 'Leveringen vandaag', size: 'tegel', open: '/leveringen',
    allowed: (c) => !!c.features.afd_magazijn,
    Body: () => {
      const { data, error } = useToday()
      return data ? <Figure value={data.totals.deliveries} note={`${data.totals.pallets} paletten, ${data.totals.containers} containers`} /> : <Loading error={error} />
    },
  },
  {
    id: 'mag_aangekomen', dept: 'magazijn', title: 'Al aangekomen', size: 'tegel', open: '/leveringen',
    allowed: (c) => !!c.features.afd_magazijn,
    Body: () => {
      const { data, error } = useToday()
      return data ? <Figure value={`${data.totals.arrived} / ${data.totals.deliveries}`} note={data.totals.no_show ? `${data.totals.no_show} no-show` : 'vandaag'} /> : <Loading error={error} />
    },
  },
  { id: 'mag_lijst', dept: 'magazijn', title: 'Poortplanning vandaag', size: 'blok', open: '/leveringen', allowed: (c) => !!c.features.afd_magazijn, Body: DeliveriesToday },

  // Kwaliteit
  {
    id: 'kw_zonder_doc', dept: 'kwaliteit', title: 'Artikels zonder DoC', size: 'tegel', open: '/dossiers',
    allowed: (c) => !!c.features.zonder_doc,
    Body: () => {
      const { data, error } = useQuality()
      const z = data?.zonder_doc
      if (!z) return <Loading error={error} />
      if ('error' in z) return <p className="error small">{z.error}</p>
      return <Figure value={nr(z.without)} tone="red" note={`van ${nr(z.total)} artikels`} />
    },
  },
  {
    id: 'kw_vragen', dept: 'kwaliteit', title: 'Open vragen', size: 'tegel', open: '/dossiers',
    allowed: (c) => !!c.features.dossiers,
    Body: () => {
      const { data, error } = useQuality()
      return data?.vragen ? <Figure value={data.vragen.open} note={`in ${data.vragen.dossiers} dossiers`} /> : <Loading error={error} />
    },
  },
  {
    id: 'kw_regelgeving', dept: 'kwaliteit', title: 'Regelgeving in overgang', size: 'tegel', open: '/regelgeving',
    allowed: (c) => !!c.features.regelgeving,
    Body: () => {
      const { data, error } = useQuality()
      return data?.regelgeving ? <Figure value={data.regelgeving.in_overgang} note={data.regelgeving.namen.join(', ') || 'geen'} /> : <Loading error={error} />
    },
  },
  { id: 'kw_groepen', dept: 'kwaliteit', title: 'Artikels zonder DoC per artikelgroep', size: 'blok', allowed: (c) => !!c.features.zonder_doc, Body: GroupsWithoutDoc },
]

export const widgetsFor = (c: Ctx, dept?: DeptKey) => WIDGETS.filter((w) => (!dept || w.dept === dept) && w.allowed(c))

/** Tegels voor wie nog niets koos: ongeveer het vroegere dashboard, plus het belangrijkste van zijn afdelingen. */
const DEFAULT = ['fact_te_keuren', 'fact_in_te_boeken', 'prod_achterstand', 'mag_vandaag', 'kw_zonder_doc', 'kw_vragen', 'kw_regelgeving', 'kw_groepen']

// ---------- mijn dashboard: één gedeelde lijst, zodat de ster overal meteen klopt ----------

let layout: string[] | null = null
let loading: Promise<void> | null = null
const subs = new Set<() => void>()
const emit = () => subs.forEach((f) => f())

function ensureLoaded() {
  if (layout || loading) return
  loading = api.getMyLayout().then(
    (r) => {
      layout = r.layout ?? DEFAULT
      emit()
    },
    () => {
      layout = DEFAULT
      emit()
    },
  )
}

export function useMyLayout(): [string[] | null, (next: string[]) => Promise<void>] {
  const value = useSyncExternalStore(
    (f) => {
      subs.add(f)
      ensureLoaded()
      return () => subs.delete(f)
    },
    () => layout,
  )
  async function save(next: string[]) {
    const before = layout
    layout = next
    emit()
    try {
      await api.saveMyLayout(next)
    } catch (err) {
      layout = before
      emit()
      throw err
    }
  }
  return [value, save]
}

/** Na afmelden niet de tegels van de vorige gebruiker tonen. */
export function forgetLayout() {
  layout = null
  loading = null
  cache.clear()
}

// ---------- weergave ----------

export function WidgetCard({
  w,
  children,
  actions,
  className = '',
  ...rest
}: { w: WidgetDef; children?: ReactNode; actions?: ReactNode; className?: string } & HTMLAttributes<HTMLElement>) {
  return (
    <section className={`widget w-${w.size} ${className}`} {...rest}>
      <div className="widget-head">
        {w.open ? (
          <a
            className="widget-title"
            href={w.open}
            onClick={(e) => {
              if (e.ctrlKey || e.metaKey || e.shiftKey) return
              e.preventDefault()
              go(w.open!)
            }}
          >
            {w.title}
          </a>
        ) : (
          <span className="widget-title">{w.title}</span>
        )}
        <span className="widget-actions">{actions}</span>
      </div>
      <div className="widget-body">{children ?? <w.Body />}</div>
    </section>
  )
}

export function StarButton({ on, onClick }: { on: boolean; onClick: () => void }) {
  return (
    <button className={`icon-btn star ${on ? 'on' : ''}`} onClick={onClick} aria-pressed={on} aria-label={on ? 'Van mijn dashboard halen' : 'Op mijn dashboard zetten'} title={on ? 'Van mijn dashboard halen' : 'Op mijn dashboard zetten'}>
      <Icon name="ster" filled={on} />
    </button>
  )
}
