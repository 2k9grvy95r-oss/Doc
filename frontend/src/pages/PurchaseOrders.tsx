import { useEffect, useMemo, useState } from 'react'
import * as api from '../api'
import { useQueryParam } from '../nav'
import type { Filter } from './purchasing'
import { errorText } from './util'
import { addDays, bucketOf, fmtDay, fmtQty, slotText } from './purchasing'

/**
 * Aankoop > Aankooporders: alle open bestellijnen bij alle leveranciers, gegroepeerd per verwachte week.
 * Verwacht = bevestigde leverdatum van de leverancier, anders de gevraagde datum.
 */

function csv(rows: (string | number | null)[][]): string {
  return rows.map((r) => r.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(';')).join('\r\n')
}

export default function PurchaseOrders() {
  const [data, setData] = useState<api.PurchasingDashboard | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const supplierParam = useQueryParam('leverancier')
  const [filter, setFilter] = useState<Filter>((useQueryParam('filter') as Filter) || 'all')
  const [q, setQ] = useState('')
  const [supplier, setSupplier] = useState(supplierParam)

  async function load() {
    setBusy(true)
    setError('')
    try {
      setData(await api.getPurchasing())
    } catch (err) {
      setError(errorText(err, 'Laden mislukt'))
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    load()
  }, [])

  const suppliers = useMemo(() => {
    const m = new Map<string, string>()
    data?.lines.forEach((x) => m.set(x.supplier_num || x.supplier_name, x.supplier_name || x.supplier_num))
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]))
  }, [data])

  const rows = useMemo(() => {
    if (!data) return []
    const needle = q.trim().toLowerCase()
    const nextEnd = addDays(data.week_end, 7)
    return data.lines.filter((x) => {
      if (supplier && (x.supplier_num || x.supplier_name) !== supplier) return false
      if (filter === 'late' && !x.late) return false
      if (filter === 'week' && (!x.expected || x.late || x.expected > data.week_end)) return false
      if (filter === 'next' && (!x.expected || x.expected <= data.week_end || x.expected > nextEnd)) return false
      if (filter === 'unconfirmed' && x.confirmed_date) return false
      if (filter === 'nodate' && x.expected) return false
      if (!needle) return true
      return [x.po_num, x.supplier_name, x.item_num, x.description, x.supplier_ref].some((v) => v.toLowerCase().includes(needle))
    })
  }, [data, filter, q, supplier])

  function exportCsv() {
    const body = csv([
      ['Verwacht', 'Bestelbon', 'Lijn', 'Leverancier', 'Artikel', 'Omschrijving', 'Besteld', 'Geleverd', 'Open', 'Eenheid', 'Gevraagd', 'Bevestigd', 'Besteldatum', 'Slot'],
      ...rows.map((x) => [x.expected ?? '', x.po_num, x.line, x.supplier_name, x.item_num, x.description, x.ordered, x.delivered, x.open_qty, x.unit, x.requested_date ?? '', x.confirmed_date ?? '', x.po_date ?? '', slotText(x)]),
    ])
    const url = URL.createObjectURL(new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'Open aankooporders.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  const heads = useMemo(() => {
    const out = new Set<number>()
    if (!data) return out
    rows.forEach((x, i) => {
      if (i === 0 || bucketOf(x, data) !== bucketOf(rows[i - 1], data)) out.add(i)
    })
    return out
  }, [rows, data])

  const t = data?.tiles
  const chip = (key: Filter, label: string, n?: number) => (
    <button className={'chip' + (filter === key ? ' on' : '')} aria-pressed={filter === key} onClick={() => setFilter(key)}>
      {label}
      {n != null && ` ${n}`}
    </button>
  )

  return (
    <div className="stack">
      <div className="page-head">
        <h1 className="page-title">Aankooporders</h1>
        <div className="buttons">
          <button className="secondary" onClick={exportCsv} disabled={!rows.length}>
            Excel
          </button>
          <button className="link" onClick={load} disabled={busy}>
            {busy ? 'Bezig…' : 'Vernieuwen'}
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Laden… (open bestelbonnen uit Adequat)</p>}
      {data && t && (
        <>
          <section className="card row">
            <label style={{ flex: '2 1 280px' }}>
              Zoeken
              <input placeholder="Bestelbon, leverancier, artikel of omschrijving" value={q} onChange={(e) => setQ(e.target.value)} />
            </label>
            <label>
              Leverancier
              <select value={supplier} onChange={(e) => setSupplier(e.target.value)}>
                <option value="">Alle leveranciers</option>
                {suppliers.map(([k, name]) => (
                  <option key={k} value={k}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </section>
          <div className="chips">
            {chip('all', 'Alle', t.orders)}
            {chip('late', 'Te laat', t.late)}
            {chip('week', 'Deze week', t.this_week)}
            {chip('next', 'Volgende week', t.next_week)}
            {chip('unconfirmed', 'Niet bevestigd', t.unconfirmed)}
            {chip('nodate', 'Zonder datum', t.no_date)}
          </div>
          <section className="card">
            <div className="picker-list tall">
              <table>
                <thead>
                  <tr>
                    <th>Verwacht</th>
                    <th>Bestelbon</th>
                    <th>Leverancier</th>
                    <th>Artikel</th>
                    <th className="num">Besteld</th>
                    <th className="num">Geleverd</th>
                    <th className="num">Open</th>
                    <th>Leverdatum</th>
                    <th>Aangemeld slot</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((x, i) => {
                    const bucket = bucketOf(x, data)
                    const head = heads.has(i)
                    return [
                      head && (
                        <tr key={'h' + bucket} className="group static">
                          <td colSpan={9}>{bucket}</td>
                        </tr>
                      ),
                      <tr key={`${x.po_num}-${x.line}`} className="static">
                        <td className={'nowrap' + (x.late ? ' err-text' : '')}>{fmtDay(x.expected)}</td>
                        <td className="nowrap">
                          <strong>{x.po_num}</strong>
                          {x.supplier_ref && <div className="muted small">{x.supplier_ref}</div>}
                        </td>
                        <td>{x.supplier_name || x.supplier_num}</td>
                        <td>
                          {x.item_num} <div className="muted small">{x.description}</div>
                        </td>
                        <td className="num nowrap">{fmtQty(x.ordered)}</td>
                        <td className="num nowrap">{fmtQty(x.delivered)}</td>
                        <td className="num nowrap">
                          {fmtQty(x.open_qty)} <span className="muted small">{x.unit}</span>
                        </td>
                        <td>
                          {x.late ? (
                            <span className="badge niet_voldaan">Te laat</span>
                          ) : x.confirmed_date ? (
                            <span className="badge voldaan">Bevestigd</span>
                          ) : x.requested_date ? (
                            <span className="badge voorwaardelijk">Gevraagd</span>
                          ) : (
                            <span className="badge">Geen datum</span>
                          )}
                        </td>
                        <td className="muted small nowrap">{slotText(x)}</td>
                      </tr>,
                    ]
                  })}
                  {!rows.length && (
                    <tr className="static">
                      <td colSpan={9} className="muted">
                        Geen open bestellijnen voor deze keuze.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
          <p className="muted small">
            Verwacht = de leverdatum die de leverancier bevestigde, anders de gevraagde datum. Aangemeld slot = de levering die de leverancier boekte met dit bestelbonnummer.
          </p>
        </>
      )}
    </div>
  )
}
