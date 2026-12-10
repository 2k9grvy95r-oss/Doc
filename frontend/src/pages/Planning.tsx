import { useEffect, useMemo, useState } from 'react'
import * as api from '../api'
import { errorText } from './util'

const fmtDate = (d: string | null) => (d ? new Date(d + 'T00:00').toLocaleDateString('nl-BE', { day: '2-digit', month: '2-digit' }) : '')
const fmtNum = (n: number | null) => (n == null ? '' : n.toLocaleString('nl-BE', { maximumFractionDigits: 0 }))

type Filter = 'all' | 'late' | 'today' | 'week'

export default function Planning() {
  const [data, setData] = useState<api.ProductionDashboard | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [days, setDays] = useState(14)
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')

  async function load(d = days) {
    setBusy(true)
    setError('')
    try {
      setData(await api.getProductionPlanning(d))
    } catch (err) {
      setError(errorText(err, 'Laden mislukt'))
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const rows = useMemo(() => {
    if (!data) return []
    const today = data.today
    const weekEnd = new Date(today + 'T00:00')
    weekEnd.setDate(weekEnd.getDate() + 6 - ((weekEnd.getDay() + 6) % 7))
    const we = weekEnd.toISOString().slice(0, 10)
    const needle = q.trim().toLowerCase()
    return data.orders.filter((o) => {
      if (filter === 'late' && !o.late) return false
      if (filter === 'today' && o.plan_date !== today) return false
      if (filter === 'week' && (o.done || !o.plan_date || o.plan_date < today || o.plan_date > we)) return false
      if (!needle) return true
      return [o.order_num, o.item_num, o.description, o.customer_order].some((v) => v.toLowerCase().includes(needle))
    })
  }, [data, filter, q])

  const weeks = useMemo(() => {
    const s = new Set<string>()
    data?.machines.forEach((m) => Object.keys(m.weeks).forEach((w) => s.add(w)))
    return [...s].sort()
  }, [data])

  const tile = (key: Filter, label: string, value: number, cls = '') => (
    <button className={'tile' + (filter === key ? ' selected' : '')} onClick={() => setFilter(filter === key ? 'all' : key)}>
      <span className="muted small">{label}</span>
      <span className={'big ' + cls}>{value}</span>
    </button>
  )

  return (
    <div className="stack dash">
      <div className="row spread">
        <h2 className="dash-title">Productieplanning</h2>
        <span className="muted small">
          Vooruit kijken{' '}
          <select
            value={days}
            onChange={(e) => {
              const d = Number(e.target.value)
              setDays(d)
              load(d)
            }}
          >
            <option value={7}>1 week</option>
            <option value={14}>2 weken</option>
            <option value={28}>4 weken</option>
            <option value={56}>8 weken</option>
          </select>{' '}
          ·{' '}
          <button className="link small" onClick={() => load()} disabled={busy}>
            {busy ? 'Bezig…' : 'Vernieuwen'}
          </button>
        </span>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Laden… (productieorders uit het ERP)</p>}
      {data && (
        <>
          <div className="tiles">
            {tile('late', 'Achter op planning', data.tiles.late, data.tiles.late ? 'red' : '')}
            {tile('today', 'Gepland vandaag', data.tiles.today)}
            {tile('week', 'Nog te doen deze week', data.tiles.this_week)}
            <div className="tile">
              <span className="muted small">Vandaag afgewerkt</span>
              <span className="big">{data.tiles.finished_today}</span>
            </div>
          </div>
          <section className="card stack">
            <div className="row spread">
              <h3>
                Productieorders
                {filter !== 'all' && (
                  <button className="link small" onClick={() => setFilter('all')}>
                    {' '}
                    (filter wissen)
                  </button>
                )}
              </h3>
              <input placeholder="Zoek order, artikel, klantorder…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div className="picker-list tall">
              <table>
                <thead>
                  <tr>
                    <th>Order</th>
                    <th>Artikel</th>
                    <th>Omschrijving</th>
                    <th>Klantorder</th>
                    <th>Gepland</th>
                    <th>Week</th>
                    <th>Ploeg</th>
                    <th className="num">Te maken</th>
                    <th className="num">Gemaakt</th>
                    <th className="num">Nog te maken</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((o) => {
                    const rest = o.plan_qty == null ? null : Math.max(0, o.plan_qty - (o.done_qty ?? 0))
                    const pct = o.plan_qty ? Math.min(100, ((o.done_qty ?? 0) / o.plan_qty) * 100) : 0
                    return (
                      <tr key={o.order_num} className={'static' + (o.late ? ' late' : '') + (o.done ? ' done' : '')}>
                        <td className="nowrap">{o.order_num}</td>
                        <td className="nowrap">{o.item_num}</td>
                        <td>{o.description}</td>
                        <td className="nowrap">{o.customer_order}</td>
                        <td className="nowrap">{fmtDate(o.plan_date)}</td>
                        <td>{o.plan_week ?? ''}</td>
                        <td>{o.shift}</td>
                        <td className="num nowrap">
                          {fmtNum(o.plan_qty)} <span className="muted small">{o.unit}</span>
                        </td>
                        <td className="num">
                          <div className="progress" title={`${pct.toFixed(0)}%`}>
                            <span style={{ width: `${pct}%` }} />
                          </div>
                          {fmtNum(o.done_qty)}
                        </td>
                        <td className="num">{fmtNum(rest)}</td>
                        <td className="nowrap">
                          {o.done ? 'Klaar' : o.late ? <span className="red">Te laat</span> : o.status || '–'}
                        </td>
                      </tr>
                    )
                  })}
                  {rows.length === 0 && (
                    <tr className="static">
                      <td colSpan={11} className="muted">
                        Geen productieorders.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <p className="muted small">
              Uit het ERP (productieorders, alleen lezen). Rood = plandatum voorbij en nog niet afgewerkt. Klik een tegel om te filteren.
            </p>
          </section>
          {data.machines.length > 0 && (
            <section className="card">
              <h3>Machinebezetting per week (uren)</h3>
              <table className="groups">
                <thead>
                  <tr>
                    <th>Machine</th>
                    {weeks.map((w) => (
                      <th key={w} className="num">
                        week van {fmtDate(w)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.machines.map((m) => (
                    <tr key={m.machine} className="static">
                      <td>{m.machine}</td>
                      {weeks.map((w) => {
                        const c = m.weeks[w]
                        if (!c) return <td key={w} />
                        const pct = c.available ? (c.planned / c.available) * 100 : 0
                        return (
                          <td key={w} className="num">
                            <div className={'progress' + (pct > 100 ? ' over' : '')} title={`${pct.toFixed(0)}%`}>
                              <span style={{ width: `${Math.min(100, pct)}%` }} />
                            </div>
                            {fmtNum(c.planned)} / {fmtNum(c.available)}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </>
      )}
    </div>
  )
}
