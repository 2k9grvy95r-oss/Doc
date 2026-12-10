import { useEffect, useState } from 'react'
import * as api from '../../api'
import { errorText } from '../util'
import { fmtDate, fmtNum, NumField, TextField, today } from './shared'

const EMPTY = { machine: '', item_num: '', order_num: '', day: today(), quantity: '', hours: '8', waste_kg: '', hot_glue: '', soft_glue: '', bottom_glue: '', paraffin: '', film: '', paper: '', remark: '' }
const num = (s: string) => (s.trim() === '' ? null : Number(s.replace(/\./g, '').replace(',', '.')))

function ArticleSheet({ machines }: { machines: string[] }) {
  const [rows, setRows] = useState<api.ArticleProduction[] | null>(null)
  const [item, setItem] = useState('')
  const [error, setError] = useState('')
  const load = () => api.listArticleProduction().then(setRows, (err) => setError(errorText(err, 'Laden mislukt')))
  useEffect(() => {
    load()
  }, [])
  async function save(itemNum: string, p: Partial<api.ArticleProduction>) {
    setError('')
    try {
      await api.saveArticleProduction(itemNum, p)
      await load()
    } catch (err) {
      setError(errorText(err, 'Bewaren mislukt'))
    }
  }
  return (
    <section className="card stack">
      <div className="row spread">
        <h3>Artikelfiche productie</h3>
        <span className="row">
          <input placeholder="Artikel, bv. ZP09857" value={item} onChange={(e) => setItem(e.target.value.toUpperCase())} style={{ width: 160 }} />
          <button className="secondary" disabled={!item.trim()} onClick={() => save(item.trim(), {}).then(() => setItem(''))}>
            Toevoegen
          </button>
        </span>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="picker-list plan-table">
        <table>
          <thead>
            <tr>
              <th>Artikel</th>
              <th className="in">Ideale machine</th>
              <th className="in">Lijm 1</th>
              <th className="in">Lijm 2</th>
              <th className="in">Bodemlijm</th>
              <th className="in num">Stuks/ploeg</th>
              <th className="num">Gemiddeld (runs)</th>
              <th className="in num">Stuks/pallet</th>
              <th className="in">Opmerking</th>
            </tr>
          </thead>
          <tbody>
            {rows?.map((a) => (
              <tr key={a.item_num} className="static">
                <td>{a.item_num}</td>
                <td className="in">
                  <select value={a.machine} onChange={(e) => save(a.item_num, { machine: e.target.value })}>
                    <option value="">–</option>
                    {[...new Set([...machines, a.machine].filter(Boolean))].map((m) => (
                      <option key={m}>{m}</option>
                    ))}
                  </select>
                </td>
                <td className="in">
                  <TextField value={a.glue1} width={80} onSave={(v) => save(a.item_num, { glue1: v })} />
                </td>
                <td className="in">
                  <TextField value={a.glue2} width={80} onSave={(v) => save(a.item_num, { glue2: v })} />
                </td>
                <td className="in">
                  <TextField value={a.bottom_glue} width={80} onSave={(v) => save(a.item_num, { bottom_glue: v })} />
                </td>
                <td className="in num">
                  <NumField value={a.pieces_per_shift} onSave={(v) => save(a.item_num, { pieces_per_shift: v })} />
                </td>
                <td className="num">{fmtNum(a.avg_per_shift)}</td>
                <td className="in num">
                  <NumField value={a.pieces_per_pallet} onSave={(v) => save(a.item_num, { pieces_per_pallet: v })} />
                </td>
                <td className="in">
                  <TextField value={a.remark} width={200} onSave={(v) => save(a.item_num, { remark: v })} />
                </td>
              </tr>
            ))}
            {rows?.length === 0 && (
              <tr className="static">
                <td colSpan={9} className="muted">
                  Nog geen artikels. Voeg ze toe of registreer een run.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export default function Runs() {
  const [runs, setRuns] = useState<api.ProductionRun[] | null>(null)
  const [machines, setMachines] = useState<string[]>([])
  const [form, setForm] = useState(EMPTY)
  const [filter, setFilter] = useState({ machine: '', item_num: '' })
  const [error, setError] = useState('')

  const load = (f = filter) =>
    api.listRuns(Object.fromEntries(Object.entries(f).filter(([, v]) => v))).then(setRuns, (err) => setError(errorText(err, 'Laden mislukt')))
  useEffect(() => {
    load()
    api.getMachines().then((m) => setMachines(m.machines.filter((x) => x.active).map((x) => x.code)), () => setMachines([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function add() {
    setError('')
    try {
      await api.addRun({ ...form, quantity: num(form.quantity) ?? 0, hours: num(form.hours), waste_kg: num(form.waste_kg) })
      setForm({ ...EMPTY, machine: form.machine, day: form.day })
      await load()
    } catch (err) {
      setError(errorText(err, 'Bewaren mislukt'))
    }
  }
  const f = (key: keyof typeof EMPTY, label: string, w = 100) => (
    <label className="small">
      {label}
      <input value={form[key]} style={{ width: w }} onChange={(e) => setForm({ ...form, [key]: key === 'item_num' ? e.target.value.toUpperCase() : e.target.value })} />
    </label>
  )

  return (
    <div className="stack">
      <section className="card stack">
        <h3>Run registreren</h3>
        {error && <p className="error">{error}</p>}
        <div className="row wrap">
          <label className="small">
            Machine
            <select value={form.machine} onChange={(e) => setForm({ ...form, machine: e.target.value })}>
              <option value="">kies…</option>
              {machines.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
          <label className="small">
            Datum
            <input type="date" value={form.day} onChange={(e) => setForm({ ...form, day: e.target.value })} />
          </label>
          {f('item_num', 'Artikel')}
          {f('order_num', 'POT', 80)}
          {f('quantity', 'Stuks')}
          {f('hours', 'Uren', 60)}
          {f('waste_kg', 'Afval kg', 70)}
          {f('hot_glue', 'Hotmelt', 80)}
          {f('soft_glue', 'Soepele lijm', 80)}
          {f('bottom_glue', 'Bodemlijm', 80)}
          {f('paraffin', 'Paraffine', 90)}
          {f('paper', 'Papier (GR)', 90)}
          {f('film', 'Film (GR)', 90)}
          {f('remark', 'Opmerking', 200)}
          <button onClick={add} disabled={!form.machine || !form.item_num || !form.quantity}>
            Registreren
          </button>
        </div>
      </section>
      <section className="card stack">
        <div className="row spread">
          <h3>Geregistreerde runs</h3>
          <span className="row">
            <select
              value={filter.machine}
              onChange={(e) => {
                const nf = { ...filter, machine: e.target.value }
                setFilter(nf)
                load(nf)
              }}
            >
              <option value="">alle machines</option>
              {machines.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
            <input
              placeholder="Artikel"
              value={filter.item_num}
              style={{ width: 120 }}
              onChange={(e) => setFilter({ ...filter, item_num: e.target.value.toUpperCase() })}
              onKeyDown={(e) => e.key === 'Enter' && load()}
              onBlur={() => load()}
            />
          </span>
        </div>
        <div className="picker-list tall">
          <table>
            <thead>
              <tr>
                <th>Datum</th>
                <th>Machine</th>
                <th>Artikel</th>
                <th>POT</th>
                <th className="num">Stuks</th>
                <th className="num">Uren</th>
                <th className="num">Per ploeg (8 u)</th>
                <th className="num">Afval kg</th>
                <th>Lijm</th>
                <th>Papier / film</th>
                <th>Opmerking</th>
                <th>Door</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {runs?.map((r) => (
                <tr key={r.id} className="static">
                  <td>{fmtDate(r.day)}</td>
                  <td>{r.machine}</td>
                  <td>{r.item_num}</td>
                  <td>{r.order_num}</td>
                  <td className="num">{fmtNum(r.quantity)}</td>
                  <td className="num">{fmtNum(r.hours, 1)}</td>
                  <td className="num">{fmtNum(r.per_shift)}</td>
                  <td className="num">{fmtNum(r.waste_kg, 1)}</td>
                  <td className="small">{[r.hot_glue, r.soft_glue, r.bottom_glue].filter(Boolean).join(' · ')}</td>
                  <td className="small">{[r.paper, r.film].filter(Boolean).join(' · ')}</td>
                  <td className="small">{r.remark}</td>
                  <td className="small muted">{r.created_by}</td>
                  <td>
                    <button className="link small" onClick={() => window.confirm('Deze run verwijderen?') && api.deleteRun(r.id).then(() => load())}>
                      ✕
                    </button>
                  </td>
                </tr>
              ))}
              {runs?.length === 0 && (
                <tr className="static">
                  <td colSpan={13} className="muted">
                    Nog geen runs.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
      <ArticleSheet machines={machines} />
    </div>
  )
}
