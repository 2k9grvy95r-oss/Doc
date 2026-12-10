import { useEffect, useState } from 'react'
import * as api from '../../api'
import { errorText } from '../util'
import { fmtDate, fmtNum, NumField } from './shared'

export default function Machines() {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.getMachines>> | null>(null)
  const [error, setError] = useState('')
  const [code, setCode] = useState('')
  const [name, setName] = useState('')

  async function load() {
    try {
      setData(await api.getMachines())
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

  const queue = (items: api.QueueItem[], withMachine = false) => (
    <table className="groups">
      <thead>
        <tr>
          <th>Volg.</th>
          <th>POT</th>
          <th>Artikel</th>
          <th>Klant</th>
          <th>Leverdatum</th>
          <th>Laatst vertrek</th>
          <th className="num">Nog te maken</th>
          <th className="num">Per ploeg</th>
          <th className="num">Ploegen</th>
          {withMachine && <th>Machine</th>}
        </tr>
      </thead>
      <tbody>
        {items.map((q) => (
          <tr key={q.order_num} className={'static' + (q.urgent ? ' urgent' : '')}>
            <td>
              <NumField value={q.sequence} width={44} onSave={(v) => run(() => api.savePlanEntry(q.order_num, { sequence: v == null ? null : Math.round(v) }))} />
            </td>
            <td>{q.order_num}</td>
            <td>
              {q.item_num} <span className="muted small">{q.description}</span>
            </td>
            <td>{q.customer_name}</td>
            <td>{fmtDate(q.delivery_date)}</td>
            <td>{fmtDate(q.latest_departure)}</td>
            <td className="num">{fmtNum(q.to_make)}</td>
            <td className="num">{fmtNum(q.pieces_per_shift) || <span className="muted">?</span>}</td>
            <td className="num">{fmtNum(q.shifts_needed, 1)}</td>
            {withMachine && (
              <td>
                <select value="" onChange={(e) => run(() => api.savePlanEntry(q.order_num, { machine: e.target.value }))}>
                  <option value="">kies…</option>
                  {data?.machines.filter((m) => m.active).map((m) => <option key={m.code}>{m.code}</option>)}
                </select>
              </td>
            )}
          </tr>
        ))}
        {items.length === 0 && (
          <tr className="static">
            <td colSpan={withMachine ? 10 : 9} className="muted">
              Niets ingepland.
            </td>
          </tr>
        )}
      </tbody>
    </table>
  )

  return (
    <div className="stack">
      {error && <p className="error">{error}</p>}
      <div className="row">
        <input placeholder="Code, bv. M1" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} style={{ width: 110 }} />
        <input placeholder="Naam (optioneel)" value={name} onChange={(e) => setName(e.target.value)} style={{ width: 180 }} />
        <button
          className="secondary"
          disabled={!code.trim()}
          onClick={() =>
            run(() => api.addMachine(code, name)).then(() => {
              setCode('')
              setName('')
            })
          }
        >
          Machine toevoegen
        </button>
      </div>
      {!data && !error && <p className="muted">Laden…</p>}
      {data?.machines.length === 0 && <p className="muted">Voeg eerst de machines toe (bv. M1, M3, M5).</p>}
      {data?.machines.map((m) => (
        <section key={m.code} className={'card stack' + (m.active ? '' : ' muted')}>
          <div className="row spread">
            <h3>
              {m.code} {m.name && <span className="muted">· {m.name}</span>}
            </h3>
            <span className="row small">
              <span className="muted">
                {m.queue.length} {m.queue.length === 1 ? 'order' : 'orders'} · {fmtNum(m.shifts, 1)} ploegen werk
              </span>
              <label className="row small">
                <input type="checkbox" checked={m.active} onChange={(e) => run(() => api.updateMachine(m.code, { active: e.target.checked }))} /> in gebruik
              </label>
            </span>
          </div>
          {queue(m.queue)}
        </section>
      ))}
      {data && data.unassigned.length > 0 && (
        <section className="card stack">
          <h3>Nog geen machine</h3>
          {queue(data.unassigned, true)}
        </section>
      )}
      <p className="muted small">
        De machine komt van het order (tabblad Orders) of anders van de artikelfiche (tabblad Productieregistratie). Per ploeg = de vaste waarde uit de
        artikelfiche, of anders het gemiddelde van de geregistreerde runs.
      </p>
    </div>
  )
}
