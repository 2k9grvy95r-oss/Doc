import { useEffect, useMemo, useState } from 'react'
import * as api from '../../api'
import { errorText } from '../util'
import { DateField, fmtDate, fmtDateTime, fmtNum, NumField, TextField } from './shared'

type Filter = 'all' | 'urgent' | 'girls' | 'ready' | 'travelling'

const FIELD_LABEL: Record<string, string> = {
  in_production: 'In productie',
  at_girls: 'Bij de meisjes',
  ready: 'Klaar',
  urgent: 'Urgent',
  remark: 'Opmerking',
  latest_departure: 'Laatst vertrek Tunis',
  machine: 'Machine',
  sequence: 'Volgorde',
}

function Details({ order, onClose }: { order: api.PlanOrder; onClose: () => void }) {
  const [history, setHistory] = useState<api.PlanChange[] | null>(null)
  useEffect(() => {
    api.getPlanHistory({ order_num: order.order_num }).then(setHistory, () => setHistory([]))
  }, [order.order_num, order.entry.updated_at])
  return (
    <section className="card stack">
      <div className="row spread">
        <h3>
          POT {order.order_num} · {order.item_num} {order.description}
        </h3>
        <button className="link" onClick={onClose}>
          Sluiten
        </button>
      </div>
      <div className="detail-grid">
        <div>
          <h4>Uit Adequat</h4>
          <dl className="facts">
            <dt>Klant</dt>
            <dd>
              {order.customer_name || '–'} {order.customer_num && <span className="muted small">{order.customer_num}</span>}
            </dd>
            <dt>Klantorder</dt>
            <dd>{order.customer_order || '–'}</dd>
            <dt>Order ontvangen</dt>
            <dd>{fmtDate(order.received_date) || '–'}</dd>
            <dt>Leverdatum klant</dt>
            <dd>
              {fmtDate(order.delivery_date) || '–'} {order.delivery_qty != null && `· ${fmtNum(order.delivery_qty)}`}
            </dd>
            <dt>Fase</dt>
            <dd>{order.status || '–'}</dd>
            <dt>Gepland</dt>
            <dd>
              {fmtDate(order.plan_date)} {order.plan_week ? `(week ${order.plan_week})` : ''}
            </dd>
            <dt>Order / afgewerkt</dt>
            <dd>
              {fmtNum(order.plan_qty)} / {fmtNum(order.done_qty)} {order.unit}
            </dd>
          </dl>
        </div>
        <div>
          <h4>Papier en film</h4>
          {order.components.length === 0 && <p className="muted small">Geen grondstoffen in Adequat.</p>}
          {order.components.map((c) => (
            <div key={c.item_num} className="small">
              {c.item_num} · {fmtNum(c.quantity, 1)} {c.unit}
            </div>
          ))}
          <h4>Productie</h4>
          <div className="small">
            Stuks per ploeg: {fmtNum(order.pieces_per_shift) || '–'}
            <br />
            Nog te maken: {fmtNum(order.to_make)} {order.shifts_needed != null && `(${fmtNum(order.shifts_needed, 1)} ploegen)`}
            <br />
            Stuks per pallet: {fmtNum(order.pieces_per_pallet) || '–'}
          </div>
          <h4>Camions</h4>
          {order.trucks.length === 0 && <p className="muted small">Nog op geen enkele camion.</p>}
          {order.trucks.map((t) => (
            <div key={t.truck_id} className="small">
              Camion {t.number} {t.departure && `(${fmtDate(t.departure)})`} · {fmtNum(t.pieces)} · {t.status}
            </div>
          ))}
        </div>
        <div>
          <h4>Geschiedenis</h4>
          {!history && <p className="muted small">Laden…</p>}
          {history?.length === 0 && <p className="muted small">Nog niets gewijzigd.</p>}
          <div className="history">
            {history?.map((h, i) => (
              <div key={i} className="small">
                <span className="muted">
                  {fmtDateTime(h.at)} · {h.user}
                </span>
                <br />
                {FIELD_LABEL[h.field] ?? h.field}: {h.old || '–'} → {h.new || '–'}
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}

export default function Orders() {
  const [data, setData] = useState<api.PlanOrders | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const [machines, setMachines] = useState<string[]>([])

  async function load(refresh = false) {
    setBusy(true)
    setError('')
    try {
      setData(await api.getPlanOrders(refresh))
    } catch (err) {
      setError(errorText(err, 'Laden mislukt'))
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    load()
    api.getMachines().then((m) => setMachines(m.machines.filter((x) => x.active).map((x) => x.code)), () => setMachines([]))
  }, [])

  async function save(o: api.PlanOrder, patch: Partial<api.PlanEntry>) {
    setError('')
    // Meteen tonen, daarna opnieuw laden (de app rekent "nog te maken" opnieuw uit).
    setData((d) => d && { ...d, orders: d.orders.map((x) => (x.order_num === o.order_num ? { ...x, entry: { ...x.entry, ...patch } } : x)) })
    try {
      await api.savePlanEntry(o.order_num, patch)
      await load()
    } catch (err) {
      setError(errorText(err, 'Bewaren mislukt'))
    }
  }

  const rows = useMemo(() => {
    if (!data) return []
    const needle = q.trim().toLowerCase()
    return data.orders.filter((o) => {
      if (filter === 'urgent' && !o.entry.urgent) return false
      if (filter === 'girls' && !o.entry.at_girls) return false
      if (filter === 'ready' && !o.entry.ready) return false
      if (filter === 'travelling' && !o.travelling) return false
      if (!needle) return true
      return [o.order_num, o.item_num, o.description, o.customer_name, o.customer_order, o.entry.remark].some((v) =>
        (v ?? '').toLowerCase().includes(needle),
      )
    })
  }, [data, filter, q])

  const tile = (key: Filter, label: string, value: string, cls = '') => (
    <button className={'tile' + (filter === key ? ' selected' : '')} onClick={() => setFilter(filter === key ? 'all' : key)}>
      <span className="muted small">{label}</span>
      <span className={'big ' + cls}>{value}</span>
    </button>
  )
  const current = data?.orders.find((o) => o.order_num === open)

  return (
    <div className="stack">
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Laden… (open productieorders uit Adequat)</p>}
      {data && (
        <>
          <div className="tiles">
            {tile('all', 'Open productieorders', fmtNum(data.tiles.open))}
            {tile('urgent', 'Urgent', fmtNum(data.tiles.urgent), data.tiles.urgent ? 'amber' : '')}
            {tile('girls', 'Bij de meisjes', fmtNum(data.tiles.at_girls))}
            {tile('ready', 'Klaar om te verzenden', fmtNum(data.tiles.ready))}
            {tile('travelling', 'Onderweg op camion', fmtNum(data.tiles.travelling))}
          </div>
          {current && <Details order={current} onClose={() => setOpen(null)} />}
          <section className="card stack">
            <div className="row spread">
              <span className="muted small">
                <span className="legend erp" /> uit Adequat &nbsp; <span className="legend in" /> invullen · Adequat gelezen om{' '}
                {fmtDateTime(data.loaded_at)} ·{' '}
                <button className="link small" onClick={() => load(true)} disabled={busy}>
                  {busy ? 'Bezig…' : 'Vernieuwen'}
                </button>
              </span>
              <input placeholder="Zoek POT, artikel, klant, opmerking…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div className="picker-list tall plan-table">
              <table>
                <thead>
                  <tr>
                    <th className="erp">POT</th>
                    <th className="erp">Ontvangen</th>
                    <th className="erp">Klant</th>
                    <th className="erp">Artikel</th>
                    <th className="erp">Omschrijving</th>
                    <th className="erp num">Order</th>
                    <th className="erp">Fase</th>
                    <th className="erp">Leverdatum</th>
                    <th className="erp">Papier / film</th>
                    <th className="in">Urgent</th>
                    <th className="in num">In productie</th>
                    <th className="in num">Bij de meisjes</th>
                    <th className="in num">Klaar</th>
                    <th>Camion</th>
                    <th className="erp num">Afgewerkt</th>
                    <th className="in">Laatst vertrek Tunis</th>
                    <th className="in">Machine</th>
                    <th className="in">Volg.</th>
                    <th className="in">Opmerking</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((o) => (
                    <tr key={o.order_num} className={'static' + (o.entry.urgent ? ' urgent' : '') + (open === o.order_num ? ' active' : '')}>
                      <td className="nowrap">
                        <button className="link" onClick={() => setOpen(open === o.order_num ? null : o.order_num)}>
                          {o.order_num}
                        </button>
                      </td>
                      <td className="nowrap">{fmtDate(o.received_date)}</td>
                      <td>{o.customer_name}</td>
                      <td className="nowrap">{o.item_num}</td>
                      <td>{o.description}</td>
                      <td className="num nowrap">{fmtNum(o.plan_qty)}</td>
                      <td className="nowrap">{o.status}</td>
                      <td className="nowrap">{fmtDate(o.delivery_date)}</td>
                      <td className="nowrap small">{o.components.map((c) => c.item_num).join(' · ')}</td>
                      <td className="in">
                        <input type="checkbox" checked={o.entry.urgent} onChange={(e) => save(o, { urgent: e.target.checked })} />
                      </td>
                      <td className="in num">
                        <NumField value={o.entry.in_production} placeholder={fmtNum(o.to_make)} onSave={(v) => save(o, { in_production: v })} />
                      </td>
                      <td className="in num">
                        <NumField value={o.entry.at_girls} onSave={(v) => save(o, { at_girls: v })} />
                      </td>
                      <td className="in num">
                        <NumField value={o.entry.ready} onSave={(v) => save(o, { ready: v })} />
                      </td>
                      <td className="nowrap small">
                        {o.trucks.map((t) => (
                          <div key={t.truck_id} className={t.status === 'aangekomen' ? 'muted' : ''}>
                            {t.number} · {fmtNum(t.pieces)}
                          </div>
                        ))}
                      </td>
                      <td className="num nowrap">{fmtNum(o.done_qty)}</td>
                      <td className="in">
                        <DateField value={o.entry.latest_departure} onSave={(v) => save(o, { latest_departure: v })} />
                      </td>
                      <td className="in">
                        <select value={o.entry.machine} onChange={(e) => save(o, { machine: e.target.value })}>
                          <option value="">{o.machine && !o.entry.machine ? `(${o.machine})` : '–'}</option>
                          {machines.map((m) => (
                            <option key={m}>{m}</option>
                          ))}
                        </select>
                      </td>
                      <td className="in">
                        <NumField value={o.entry.sequence} width={44} onSave={(v) => save(o, { sequence: v == null ? null : Math.round(v) })} />
                      </td>
                      <td className="in">
                        <TextField value={o.entry.remark} width={220} onSave={(v) => save(o, { remark: v })} />
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr className="static">
                      <td colSpan={19} className="muted">
                        Geen productieorders.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <p className="muted small">
              Wat je invult wordt meteen bewaard, met je naam en het tijdstip. Laat "In productie" leeg en de app rekent zelf: order − afgewerkt − bij de
              meisjes − klaar − onderweg. Klik een POT-nummer voor details en geschiedenis.
            </p>
          </section>
        </>
      )}
    </div>
  )
}
