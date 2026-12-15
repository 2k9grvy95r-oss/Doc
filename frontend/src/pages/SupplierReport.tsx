import { useMemo, useState, type ChangeEvent, type FormEvent } from 'react'
import * as api from '../api'
import { errorText } from './util'

/**
 * Aankoop > Leveranciers per artikel: per leverancier de aangekochte aantallen per artikel in twee periodes,
 * gefilterd op type voorraad artikel (ItemStat3: P-ST, B-ST, B-KL …), met of zonder stopartikels, en de marge.
 */

const qty = (n: number) => n.toLocaleString('nl-BE', { maximumFractionDigits: 0 })
const pct = (n: number | null, sign = false) => (n == null ? '–' : `${sign && n > 0 ? '+' : ''}${n.toLocaleString('nl-BE', { maximumFractionDigits: 1 })}`)
const tone = (n: number | null) => (n == null || n === 0 ? '' : n > 0 ? 'ok-text' : 'err-text')

function lastYear() {
  const y = new Date().getFullYear()
  return { a_from: `${y - 1}-01-01`, a_to: `${y - 1}-12-31`, b_from: `${y}-01-01`, b_to: new Date().toISOString().slice(0, 10) }
}

function csv(rows: (string | number | null)[][]): string {
  return rows.map((r) => r.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(';')).join('\r\n')
}

export default function SupplierReport() {
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<api.SupplierSummary[]>([])
  const [supplier, setSupplier] = useState<api.SupplierSummary | null>(null)
  const [periods, setPeriods] = useState(lastYear)
  const [data, setData] = useState<api.SupplierReport | null>(null)
  const [types, setTypes] = useState<Set<string> | null>(null) // null = alle types
  const [withStop, setWithStop] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function search(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      const found = await api.searchSuppliers(query)
      setHits(found)
      if (found.length === 1) pick(found[0])
    } catch (err) {
      setError(errorText(err, 'Zoeken mislukt'))
    }
  }
  function pick(s: api.SupplierSummary) {
    setSupplier(s)
    setHits([])
    setQuery(`${s.name} (${s.supplier_num})`)
    setData(null)
  }

  async function run() {
    if (!supplier) return
    setBusy(true)
    setError('')
    try {
      setData(await api.getSupplierReport({ supplier: supplier.supplier_num, ...periods }))
      setTypes(null)
    } catch (err) {
      setError(errorText(err, 'Rapport maken mislukt'))
    } finally {
      setBusy(false)
    }
  }

  const rows = useMemo(
    () => (data ? data.items.filter((x) => (x.stop ? withStop : !types || types.has(x.type))) : []),
    [data, types, withStop],
  )
  const total = useMemo(() => {
    const t = { qa: 0, qb: 0, ra: 0, rb: 0, ca: 0, cb: 0 }
    for (const x of rows) {
      t.qa += x.qty_a
      t.qb += x.qty_b
      if (x.margin_a != null && x.price_a != null) {
        t.ra += x.revenue_a
        t.ca += x.price_a * x.sold_a
      }
      if (x.margin_b != null && x.price_b != null) {
        t.rb += x.revenue_b
        t.cb += x.price_b * x.sold_b
      }
    }
    const ma = t.ra ? Math.round(((t.ra - t.ca) / t.ra) * 1000) / 10 : null
    const mb = t.rb ? Math.round(((t.rb - t.cb) / t.rb) * 1000) / 10 : null
    return { ...t, ma, mb, change: t.qa ? Math.round(((t.qb - t.qa) / t.qa) * 1000) / 10 : null, diff: ma != null && mb != null ? Math.round((mb - ma) * 10) / 10 : null }
  }, [rows])

  function toggleType(t: string) {
    const all = data?.types ?? []
    const next = new Set(types ?? all)
    if (next.has(t)) next.delete(t)
    else next.add(t)
    setTypes(next.size === all.length ? null : next)
  }

  const label = (from: string, to: string) => `${new Date(from + 'T00:00').toLocaleDateString('nl-BE')} – ${new Date(to + 'T00:00').toLocaleDateString('nl-BE')}`

  function exportCsv() {
    if (!data || !supplier) return
    const pa = label(periods.a_from, periods.a_to)
    const pb = label(periods.b_from, periods.b_to)
    const body = csv([
      [`Leverancier: ${supplier.name} (${supplier.supplier_num})`],
      ['Artikel', 'Omschrijving', 'Type', 'Eenheid', `Aangekocht ${pa}`, `Aangekocht ${pb}`, 'Verschil %', `Marge % ${pa}`, `Marge % ${pb}`, 'Margeverschil (pt)'],
      ...rows.map((x) => [x.item_num, x.description, x.type, x.unit, x.qty_a, x.qty_b, x.change, x.margin_a, x.margin_b, x.margin_diff]),
      ['Totaal', '', '', '', total.qa, total.qb, total.change, total.ma, total.mb, total.diff],
    ])
    const url = URL.createObjectURL(new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `Aankopen per artikel - ${supplier.name}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const setP = (k: keyof typeof periods) => (e: ChangeEvent<HTMLInputElement>) => setPeriods({ ...periods, [k]: e.target.value })

  return (
    <div className="stack">
      <div className="page-head">
        <h1 className="page-title">Leveranciers per artikel</h1>
        <div className="buttons">
          <button className="secondary" onClick={exportCsv} disabled={!rows.length}>
            Excel
          </button>
        </div>
      </div>
      <section className="card stack">
        <form className="row" onSubmit={search}>
          <label style={{ flex: '2 1 280px' }}>
            Leverancier
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setSupplier(null)
              }}
              placeholder="Naam of nummer, Enter om te zoeken"
              required
            />
          </label>
          <button type="submit" className="secondary">
            Zoeken
          </button>
        </form>
        {hits.length > 0 && (
          <div className="picker-list">
            <table>
              <tbody>
                {hits.map((s) => (
                  <tr key={s.supplier_num} onClick={() => pick(s)}>
                    <td className="nowrap">{s.supplier_num}</td>
                    <td>
                      {s.name} {s.blocked && <span className="badge niet_voldaan">geblokkeerd</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="row">
          <label>
            Periode 1 van
            <input type="date" value={periods.a_from} onChange={setP('a_from')} />
          </label>
          <label>
            tot
            <input type="date" value={periods.a_to} onChange={setP('a_to')} />
          </label>
          <label>
            Periode 2 van
            <input type="date" value={periods.b_from} onChange={setP('b_from')} />
          </label>
          <label>
            tot
            <input type="date" value={periods.b_to} onChange={setP('b_to')} />
          </label>
          <button onClick={run} disabled={!supplier || busy}>
            {busy ? 'Bezig…' : 'Rapport maken'}
          </button>
        </div>
        {data && (
          <div className="row tight">
            <span className="muted small">Type voorraad</span>
            <div className="chips">
              {data.types.map((t) => (
                <button key={t} className={'chip' + (!types || types.has(t) ? ' on' : '')} aria-pressed={!types || types.has(t)} onClick={() => toggleType(t)}>
                  {t}
                </button>
              ))}
              {!data.types.length && <span className="muted small">geen type ingevuld</span>}
            </div>
            <label className="row">
              <input type="checkbox" checked={withStop} onChange={(e) => setWithStop(e.target.checked)} /> Ook stopartikels
            </label>
          </div>
        )}
      </section>
      {error && <p className="error">{error}</p>}
      {data && supplier && (
        <section className="card">
          <div className="picker-list tall">
            <table>
              <thead>
                <tr>
                  <th>Artikel</th>
                  <th>Type</th>
                  <th className="num">
                    Aangekocht
                    <div className="muted small">{label(periods.a_from, periods.a_to)}</div>
                  </th>
                  <th className="num">
                    Aangekocht
                    <div className="muted small">{label(periods.b_from, periods.b_to)}</div>
                  </th>
                  <th className="num">Verschil %</th>
                  <th className="num">Marge % periode 1</th>
                  <th className="num">Marge % periode 2</th>
                  <th className="num">Margeverschil (pt)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((x) => (
                  <tr key={x.item_num} className={'static' + (x.stop ? ' done' : '')}>
                    <td>
                      <strong>{x.item_num}</strong> <div className="muted small">{x.description}</div>
                    </td>
                    <td className="nowrap">{x.type || '–'}</td>
                    <td className="num nowrap">
                      {qty(x.qty_a)} <span className="muted small">{x.unit}</span>
                    </td>
                    <td className="num nowrap">
                      {qty(x.qty_b)} <span className="muted small">{x.unit}</span>
                    </td>
                    <td className={'num ' + tone(x.change)}>{pct(x.change, true)}</td>
                    <td className="num">{pct(x.margin_a)}</td>
                    <td className="num">{pct(x.margin_b)}</td>
                    <td className={'num ' + tone(x.margin_diff)}>{pct(x.margin_diff, true)}</td>
                  </tr>
                ))}
                {!rows.length && (
                  <tr className="static">
                    <td colSpan={8} className="muted">
                      Geen aankopen bij deze leverancier in deze periodes.
                    </td>
                  </tr>
                )}
                {rows.length > 0 && (
                  <tr className="group static">
                    <td colSpan={2}>Totaal {supplier.name}</td>
                    <td className="num">{qty(total.qa)}</td>
                    <td className="num">{qty(total.qb)}</td>
                    <td className={'num ' + tone(total.change)}>{pct(total.change, true)}</td>
                    <td className="num">{pct(total.ma)}</td>
                    <td className="num">{pct(total.mb)}</td>
                    <td className={'num ' + tone(total.diff)}>{pct(total.diff, true)}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
      <p className="muted small">
        Aangekocht = bestellijnen bij deze leverancier met een besteldatum in de periode, in voorraadeenheid. Marge = (omzet − aankoopprijs × verkocht aantal) / omzet, over alle
        gefactureerde verkopen van het artikel in die periode; aankoopprijs = gemiddelde prijs bij deze leverancier in die periode (anders die van de andere periode, anders de laatste aankoopprijs).
        Totaal over verschillende eenheden is enkel indicatief.
      </p>
    </div>
  )
}
