import { useEffect, useState } from 'react'
import * as api from '../../api'
import { errorText } from '../util'
import { fmtDate, fmtNum } from './shared'

const EMPTY_LINE: api.TruckLine = {
  order_num: '',
  item_num: '',
  description: '',
  pallets: null,
  boxes_per_pallet: null,
  box_format: '',
  layers: null,
  pieces_per_box: null,
  weight_per_box: null,
  pallet_ids: '',
  remark: '',
}

const num = (s: string) => {
  const clean = s.replace(/\s|\./g, '').replace(',', '.')
  return clean === '' || Number.isNaN(Number(clean)) ? null : Number(clean)
}

function TruckEditor({ id, statuses, orders, onChanged, onDeleted }: { id: number; statuses: string[]; orders: api.PlanOrder[]; onChanged: () => void; onDeleted: () => void }) {
  const [truck, setTruck] = useState<api.Truck | null>(null)
  const [lines, setLines] = useState<api.TruckLine[]>([])
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')

  useEffect(() => {
    api.getTruck(id).then(
      (t) => {
        setTruck(t)
        setLines(t.lines ?? [])
        setDirty(false)
      },
      (err) => setError(errorText(err, 'Laden mislukt')),
    )
  }, [id])

  async function patch(p: Partial<api.Truck>) {
    setError('')
    try {
      const t = await api.updateTruck(id, p)
      setTruck((old) => (old ? { ...t, lines: old.lines } : t))
      onChanged()
    } catch (err) {
      setError(errorText(err, 'Bewaren mislukt'))
    }
  }

  function setLine(i: number, p: Partial<api.TruckLine>) {
    setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...p } : l)))
    setDirty(true)
  }
  function pickOrder(i: number, orderNum: string) {
    const o = orders.find((x) => x.order_num === orderNum)
    setLine(i, o ? { order_num: orderNum, item_num: o.item_num, description: o.description } : { order_num: orderNum })
  }

  async function saveLines() {
    setError('')
    try {
      const t = await api.saveTruckLines(id, lines)
      setTruck(t)
      setLines(t.lines ?? [])
      setDirty(false)
      setSaved('Paklijst bewaard')
      setTimeout(() => setSaved(''), 2500)
      onChanged()
    } catch (err) {
      setError(errorText(err, 'Bewaren mislukt'))
    }
  }

  async function remove() {
    if (!truck || !window.confirm(`Camion ${truck.number} met zijn paklijst verwijderen?`)) return
    await api.deleteTruck(id)
    onDeleted()
  }

  if (!truck) return <section className="card">{error ? <p className="error">{error}</p> : <p className="muted">Laden…</p>}</section>
  const totals = lines.reduce(
    (t, l) => {
      const boxes = (l.pallets ?? 0) * (l.boxes_per_pallet ?? 0)
      return { pallets: t.pallets + (l.pallets ?? 0), boxes: t.boxes + boxes, pieces: t.pieces + boxes * (l.pieces_per_box ?? 0), weight: t.weight + boxes * (l.weight_per_box ?? 0) }
    },
    { pallets: 0, boxes: 0, pieces: 0, weight: 0 },
  )

  return (
    <section className="card stack">
      <div className="row spread">
        <h3>Camion {truck.number}</h3>
        <div className="buttons">
          <button className="secondary" onClick={() => api.downloadTruckXlsx(truck)} disabled={dirty}>
            Paklijst (Excel)
          </button>
          <button className="link danger" onClick={remove}>
            Verwijderen
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="row wrap">
        <label>
          Nummer
          <input defaultValue={truck.number} onBlur={(e) => e.target.value !== truck.number && patch({ number: e.target.value })} style={{ width: 80 }} />
        </label>
        <label>
          Nummerplaat
          <input defaultValue={truck.plate} onBlur={(e) => e.target.value !== truck.plate && patch({ plate: e.target.value })} style={{ width: 120 }} />
        </label>
        <label>
          Vertrek
          <input type="date" value={truck.departure ?? ''} onChange={(e) => patch({ departure: e.target.value || null })} />
        </label>
        <label>
          Status
          <select value={truck.status} onChange={(e) => patch({ status: e.target.value })}>
            {statuses.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label style={{ flex: 1 }}>
          Opmerking
          <input defaultValue={truck.remark} onBlur={(e) => e.target.value !== truck.remark && patch({ remark: e.target.value })} />
        </label>
      </div>
      <div className="picker-list plan-table">
        <table>
          <thead>
            <tr>
              <th>WO (POT)</th>
              <th>Ref</th>
              <th>Omschrijving</th>
              <th className="num">Paletten</th>
              <th className="num">Colis/pal.</th>
              <th className="num">Colis</th>
              <th>Formaat carton</th>
              <th className="num">Lagen/pal.</th>
              <th className="num">Zakken/colis</th>
              <th className="num">Zakken</th>
              <th className="num">Kg/colis</th>
              <th className="num">Kg</th>
              <th>Palet-ID's</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {lines.map((l, i) => {
              const boxes = (l.pallets ?? 0) * (l.boxes_per_pallet ?? 0)
              const n = (key: keyof api.TruckLine, w = 64) => (
                <input className="cell-input num" style={{ width: w }} defaultValue={fmtNum(l[key] as number | null, 2)} onBlur={(e) => setLine(i, { [key]: num(e.target.value) })} />
              )
              const t = (key: keyof api.TruckLine, w = 110) => (
                <input className="cell-input" style={{ width: w }} value={(l[key] as string) ?? ''} onChange={(e) => setLine(i, { [key]: e.target.value })} />
              )
              return (
                <tr key={l.id ?? i} className="static">
                  <td>
                    <input className="cell-input" list="truck-orders" style={{ width: 80 }} value={l.order_num} onChange={(e) => pickOrder(i, e.target.value)} />
                  </td>
                  <td>{t('item_num', 90)}</td>
                  <td>{t('description', 160)}</td>
                  <td className="num">{n('pallets', 50)}</td>
                  <td className="num">{n('boxes_per_pallet', 50)}</td>
                  <td className="num">{fmtNum(boxes)}</td>
                  <td>{t('box_format', 90)}</td>
                  <td className="num">{n('layers', 44)}</td>
                  <td className="num">{n('pieces_per_box')}</td>
                  <td className="num">{fmtNum(boxes * (l.pieces_per_box ?? 0))}</td>
                  <td className="num">{n('weight_per_box', 54)}</td>
                  <td className="num">{fmtNum(boxes * (l.weight_per_box ?? 0), 1)}</td>
                  <td>{t('pallet_ids', 180)}</td>
                  <td>
                    <button
                      className="link small"
                      onClick={() => {
                        setLines((ls) => ls.filter((_, j) => j !== i))
                        setDirty(true)
                      }}
                    >
                      ✕
                    </button>
                  </td>
                </tr>
              )
            })}
            <tr className="static total">
              <td colSpan={3}>Totaal</td>
              <td className="num">{fmtNum(totals.pallets)}</td>
              <td />
              <td className="num">{fmtNum(totals.boxes)}</td>
              <td colSpan={3} />
              <td className="num">{fmtNum(totals.pieces)}</td>
              <td />
              <td className="num">{fmtNum(totals.weight, 1)}</td>
              <td colSpan={2} />
            </tr>
          </tbody>
        </table>
        <datalist id="truck-orders">
          {orders.map((o) => (
            <option key={o.order_num} value={o.order_num}>
              {o.item_num} {o.description} · klaar {fmtNum(o.entry.ready)}
            </option>
          ))}
        </datalist>
      </div>
      <div className="row">
        <button
          className="secondary"
          onClick={() => {
            setLines((ls) => [...ls, { ...EMPTY_LINE, id: -Date.now() }])
            setDirty(true)
          }}
        >
          Lijn toevoegen
        </button>
        <button onClick={saveLines} disabled={!dirty}>
          Paklijst bewaren
        </button>
        {saved && <span className="muted small">{saved}</span>}
        {dirty && <span className="muted small">Niet bewaarde wijzigingen</span>}
      </div>
    </section>
  )
}

export default function Trucks() {
  const [data, setData] = useState<{ statuses: string[]; trucks: api.Truck[] } | null>(null)
  const [orders, setOrders] = useState<api.PlanOrder[]>([])
  const [open, setOpen] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [number, setNumber] = useState('')

  const load = () => api.listTrucks().then(setData, (err) => setError(errorText(err, 'Laden mislukt')))
  useEffect(() => {
    load()
    api.getPlanOrders().then((d) => setOrders(d.orders), () => setOrders([]))
  }, [])

  async function create() {
    setError('')
    try {
      const t = await api.createTruck({ number })
      setNumber('')
      await load()
      setOpen(t.id)
    } catch (err) {
      setError(errorText(err, 'Aanmaken mislukt'))
    }
  }

  return (
    <div className="dash-grid wide-right">
      <section className="card stack">
        <h3>Camions</h3>
        <div className="row">
          <input placeholder="Nummer, bv. 73" value={number} onChange={(e) => setNumber(e.target.value)} style={{ width: 120 }} onKeyDown={(e) => e.key === 'Enter' && number && create()} />
          <button onClick={create} disabled={!number.trim()}>
            Nieuwe camion
          </button>
        </div>
        {error && <p className="error">{error}</p>}
        <table className="groups">
          <thead>
            <tr>
              <th>Camion</th>
              <th>Vertrek</th>
              <th>Status</th>
              <th className="num">Pal.</th>
              <th className="num">Kg</th>
            </tr>
          </thead>
          <tbody>
            {data?.trucks.map((t) => (
              <tr key={t.id} className={open === t.id ? 'active' : ''} onClick={() => setOpen(t.id)}>
                <td>
                  {t.number} <span className="muted small">{t.plate}</span>
                </td>
                <td>{fmtDate(t.departure)}</td>
                <td>{t.status}</td>
                <td className="num">{fmtNum(t.totals.pallets)}</td>
                <td className="num">{fmtNum(t.totals.weight)}</td>
              </tr>
            ))}
            {data?.trucks.length === 0 && (
              <tr className="static">
                <td colSpan={5} className="muted">
                  Nog geen camions.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
      {open !== null && data && (
        <TruckEditor
          key={open}
          id={open}
          statuses={data.statuses}
          orders={orders}
          onChanged={load}
          onDeleted={() => {
            setOpen(null)
            load()
          }}
        />
      )}
    </div>
  )
}
