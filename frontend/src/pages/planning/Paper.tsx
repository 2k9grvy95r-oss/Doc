import { useEffect, useState } from 'react'
import * as api from '../../api'
import { errorText } from '../util'
import { fmtDate, fmtDateTime, fmtNum, NumField, TextField } from './shared'

export default function Paper() {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.getPaper>> | null>(null)
  const [error, setError] = useState('')
  const [onlyShort, setOnlyShort] = useState(false)
  const [ship, setShip] = useState({ item_num: '', kg: '', carrier: 'Wesly', sent: '', eta: '' })
  const [newItem, setNewItem] = useState('')

  async function load(refresh = false) {
    setError('')
    try {
      setData(await api.getPaper(refresh))
    } catch (err) {
      setError(errorText(err, 'Laden mislukt'))
    }
  }
  useEffect(() => {
    load()
  }, [])

  async function run(fn: () => Promise<unknown>) {
    setError('')
    try {
      await fn()
      await load()
    } catch (err) {
      setError(errorText(err, 'Bewaren mislukt'))
    }
  }

  const rows = data?.rows.filter((r) => !onlyShort || r.short > 0 || r.to_send > 0) ?? []
  const open = data?.shipments.filter((s) => !s.arrived) ?? []

  return (
    <div className="stack">
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Laden…</p>}
      {data && (
        <>
          <div className="tiles">
            <div className="tile">
              <span className="muted small">GR-codes met tekort</span>
              <span className={'big ' + (data.rows.some((r) => r.short > 0) ? 'red' : '')}>{data.rows.filter((r) => r.short > 0).length}</span>
              <span className="muted small">ook na wat besteld is</span>
            </div>
            <div className="tile">
              <span className="muted small">Te versturen naar Tunis</span>
              <span className="big">{fmtNum(data.rows.reduce((s, r) => s + r.to_send, 0))} kg</span>
            </div>
            <div className="tile">
              <span className="muted small">Onderweg</span>
              <span className="big">{fmtNum(open.reduce((s, x) => s + x.kg, 0))} kg</span>
              <span className="muted small">{open.length} zendingen</span>
            </div>
          </div>
          <section className="card stack">
            <div className="row spread">
              <h3>Papier en film per GR-code</h3>
              <span className="row">
                <label className="row small">
                  <input type="checkbox" checked={onlyShort} onChange={(e) => setOnlyShort(e.target.checked)} /> Enkel wat te versturen of te kort is
                </label>
                <input placeholder="GR-code toevoegen" value={newItem} onChange={(e) => setNewItem(e.target.value.toUpperCase())} style={{ width: 150 }} />
                <button className="secondary" disabled={!newItem.trim()} onClick={() => run(() => api.savePaperStock(newItem.trim(), { stock_kg: 0 })).then(() => setNewItem(''))}>
                  Toevoegen
                </button>
                <button className="link small" onClick={() => load(true)}>
                  Vernieuwen
                </button>
              </span>
            </div>
            <div className="picker-list tall plan-table">
              <table>
                <thead>
                  <tr>
                    <th className="erp">GR</th>
                    <th className="erp">Omschrijving</th>
                    <th className="erp num">Nodig voor planning</th>
                    <th className="in num">Rollen</th>
                    <th className="in num">Stock Tunis (kg)</th>
                    <th className="num">Onderweg</th>
                    <th className="num">Te versturen</th>
                    <th className="erp num">Besteld (Pöls, Mondi…)</th>
                    <th className="num">Tekort</th>
                    <th className="in">Opmerking</th>
                    <th>Bijgewerkt</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.item_num} className={'static' + (r.short > 0 ? ' late' : '')}>
                      <td className="nowrap">{r.item_num}</td>
                      <td>{r.description}</td>
                      <td className="num" title={r.orders.length ? `POT ${r.orders.join(', ')}` : ''}>
                        {fmtNum(r.need)}
                      </td>
                      <td className="in num">
                        <NumField value={r.rolls} width={60} onSave={(v) => run(() => api.savePaperStock(r.item_num, { rolls: v }))} />
                      </td>
                      <td className="in num">
                        <NumField value={r.stock_kg} onSave={(v) => run(() => api.savePaperStock(r.item_num, { stock_kg: v }))} />
                      </td>
                      <td className="num">{fmtNum(r.en_route)}</td>
                      <td className="num">{r.to_send > 0 ? <strong>{fmtNum(r.to_send)}</strong> : '0'}</td>
                      <td className="num">{fmtNum(r.ordered)}</td>
                      <td className="num">{r.short > 0 ? <span className="red">{fmtNum(r.short)}</span> : '0'}</td>
                      <td className="in">
                        <TextField value={r.remark} onSave={(v) => run(() => api.savePaperStock(r.item_num, { remark: v }))} />
                      </td>
                      <td className="small muted nowrap">{r.updated_at ? `${fmtDateTime(r.updated_at)} · ${r.updated_by}` : ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small">
              Nodig = papier en film van de open productieorders in Adequat (naar rato van wat nog niet afgewerkt is). Te versturen = nodig − stock Tunis −
              onderweg. Tekort = wat daarna nog ontbreekt, ook na de open aankooporders.
            </p>
          </section>
          <div className="dash-grid">
            <section className="card stack">
              <h3>Onderweg naar Tunis</h3>
              <div className="row wrap">
                <input placeholder="GR-code" value={ship.item_num} onChange={(e) => setShip({ ...ship, item_num: e.target.value.toUpperCase() })} style={{ width: 100 }} />
                <input placeholder="kg" value={ship.kg} onChange={(e) => setShip({ ...ship, kg: e.target.value })} style={{ width: 80 }} />
                <input placeholder="vervoerder" value={ship.carrier} onChange={(e) => setShip({ ...ship, carrier: e.target.value })} style={{ width: 100 }} />
                <label className="small">
                  verstuurd <input type="date" value={ship.sent} onChange={(e) => setShip({ ...ship, sent: e.target.value })} />
                </label>
                <label className="small">
                  aankomst <input type="date" value={ship.eta} onChange={(e) => setShip({ ...ship, eta: e.target.value })} />
                </label>
                <button
                  disabled={!ship.item_num || !ship.kg}
                  onClick={() =>
                    run(() =>
                      api.addShipment({ item_num: ship.item_num, kg: Number(ship.kg.replace(/\./g, '').replace(',', '.')), carrier: ship.carrier, sent: ship.sent || null, eta: ship.eta || null }),
                    ).then(() => setShip({ ...ship, item_num: '', kg: '' }))
                  }
                >
                  Toevoegen
                </button>
              </div>
              <table className="groups">
                <thead>
                  <tr>
                    <th>GR</th>
                    <th className="num">kg</th>
                    <th>Vervoerder</th>
                    <th>Verstuurd</th>
                    <th>Aankomst</th>
                    <th>Aangekomen</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {data.shipments.map((s) => (
                    <tr key={s.id} className={'static' + (s.arrived ? ' done' : '')}>
                      <td>{s.item_num}</td>
                      <td className="num">{fmtNum(s.kg)}</td>
                      <td>{s.carrier}</td>
                      <td>{fmtDate(s.sent)}</td>
                      <td>{fmtDate(s.eta)}</td>
                      <td>
                        <input type="checkbox" checked={s.arrived} onChange={(e) => run(() => api.updateShipment(s.id, { arrived: e.target.checked }))} />
                      </td>
                      <td>
                        <button className="link small" onClick={() => window.confirm('Deze zending verwijderen?') && run(() => api.deleteShipment(s.id))}>
                          ✕
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="muted small">Vink "aangekomen" aan en tel het papier bij de stock in Tunis.</p>
            </section>
            <section className="card stack">
              <h3>Besteld bij leveranciers (Adequat)</h3>
              <table className="groups">
                <thead>
                  <tr>
                    <th>Bestelling</th>
                    <th>Leverancier</th>
                    <th>GR</th>
                    <th className="num">Nog te leveren</th>
                    <th>Leverdatum</th>
                  </tr>
                </thead>
                <tbody>
                  {data.purchases.map((p) => (
                    <tr key={`${p.po_num}-${p.line}`} className="static">
                      <td>{p.po_num}</td>
                      <td>{p.supplier_name}</td>
                      <td>{p.item_num}</td>
                      <td className="num">
                        {fmtNum((p.quantity ?? 0) - (p.delivered ?? 0))} {p.unit}
                      </td>
                      <td>{fmtDate(p.delivery_date)}</td>
                    </tr>
                  ))}
                  {data.purchases.length === 0 && (
                    <tr className="static">
                      <td colSpan={5} className="muted">
                        Geen open bestellingen voor deze GR-codes.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </section>
          </div>
        </>
      )}
    </div>
  )
}
