import { useCallback, useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import { useSegment } from '../nav'
import { errorText } from './util'

const STATUS: Record<api.DeliveryStatus, string> = {
  gepland: 'Gepland',
  aangekomen: 'Aangekomen',
  gelost: 'Gelost',
  no_show: 'No-show',
  geannuleerd: 'Geannuleerd',
}
const WEEKDAYS = ['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo']

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const parse = (s: string) => {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y, m - 1, d)
}
const addDays = (s: string, n: number) => {
  const d = parse(s)
  d.setDate(d.getDate() + n)
  return iso(d)
}
const longDate = (s: string) => {
  const t = parse(s).toLocaleDateString('nl-BE', { weekday: 'long', day: 'numeric', month: 'long' })
  return t.charAt(0).toUpperCase() + t.slice(1)
}
const time = (s: string | null) => (s ? new Date(s).toLocaleTimeString('nl-BE', { hour: '2-digit', minute: '2-digit' }) : '')
const load = (d: { pallets: number; containers: number }) =>
  [d.pallets ? `${d.pallets} pal` : '', d.containers ? `${d.containers} cont.` : ''].filter(Boolean).join(' · ') || '–'

function DayPlanning() {
  const [day, setDay] = useState(iso(new Date()))
  const [plan, setPlan] = useState<api.DayPlan | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [move, setMove] = useState<{ day: string; start: string; gate_id: number } | null>(null)

  const reload = useCallback(() => {
    api.dayPlan(day).then(setPlan, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [day])
  useEffect(() => {
    setSelected(null)
    reload()
    const t = setInterval(reload, 60000)
    return () => clearInterval(t)
  }, [reload])

  const sel = plan?.deliveries.find((d) => d.id === selected) ?? null
  useEffect(() => {
    setMove(sel ? { day: sel.day, start: sel.start, gate_id: sel.gate_id } : null)
  }, [sel?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  async function save(data: Parameters<typeof api.updateDelivery>[1]) {
    if (!sel) return
    setError('')
    try {
      await api.updateDelivery(sel.id, data)
      reload()
    } catch (err) {
      if (err instanceof api.ApiError && err.status === 409 && !data.force) {
        if (window.confirm(`${err.message}\n\nToch verplaatsen?`)) return save({ ...data, force: true })
        return
      }
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  function submitMove(e: FormEvent) {
    e.preventDefault()
    if (move) save(move)
  }

  const active = plan?.deliveries.filter((d) => d.status !== 'geannuleerd') ?? []
  const cancelled = plan?.deliveries.filter((d) => d.status === 'geannuleerd') ?? []

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
        <h2 style={{ margin: 0 }}>{longDate(day)}</h2>
        <div className="buttons">
          <button className="secondary" onClick={() => setDay(addDays(day, -1))} aria-label="Vorige dag">
            ‹
          </button>
          <button className="secondary" onClick={() => setDay(iso(new Date()))}>
            Vandaag
          </button>
          <input type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
          <button className="secondary" onClick={() => setDay(addDays(day, 1))} aria-label="Volgende dag">
            ›
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {plan && (
        <>
          <div className="tiles">
            <div className="card tile">
              <span className="muted small">Leveringen</span>
              <strong>{plan.totals.deliveries}</strong>
            </div>
            <div className="card tile">
              <span className="muted small">Paletten</span>
              <strong>
                {plan.totals.pallets} <small className="muted">/ {plan.totals.pallet_capacity}</small>
              </strong>
            </div>
            <div className="card tile">
              <span className="muted small">Containers</span>
              <strong>
                {plan.totals.containers} <small className="muted">/ {plan.totals.container_capacity}</small>
              </strong>
            </div>
            <div className="card tile">
              <span className="muted small">Aangekomen</span>
              <strong>
                {plan.totals.arrived} <small className="muted">van {plan.totals.deliveries}</small>
              </strong>
            </div>
          </div>
          {plan.closed && <p className="muted">Geen leveringen mogelijk: {plan.closed}</p>}
          {plan.gates.length === 0 ? (
            <p className="muted">Er zijn nog geen poorten. Stel ze in bij "Poorten en uren".</p>
          ) : (
            <div className="dock-layout">
              <div className="card dock-scroll">
                <div className="dock-grid" style={{ gridTemplateColumns: `56px repeat(${plan.gates.length}, minmax(140px, 1fr))` }}>
                  <div />
                  {plan.gates.map((g) => (
                    <div key={g.id} className="dock-head">
                      <strong>{g.name}</strong>
                      <span className="muted small">
                        {g.max_pallets} pal{g.max_containers ? ` · ${g.max_containers} cont.` : ''}
                      </span>
                    </div>
                  ))}
                  {plan.times.map((t) => (
                    <SlotRow key={t} time={t} gates={plan.gates} deliveries={active} selected={selected} onSelect={setSelected} />
                  ))}
                </div>
                {cancelled.length > 0 && (
                  <p className="muted small">
                    Geannuleerd: {cancelled.map((d) => `${d.start} ${d.supplier_name} (${d.reference})`).join(', ')}
                  </p>
                )}
              </div>
              <div className="card stack dock-detail">
                {!sel ? (
                  <p className="muted">Klik op een levering om ze aan te melden, te lossen of te verplaatsen.</p>
                ) : (
                  <>
                    <span className="muted small">
                      {sel.start} · {sel.gate} · {sel.reference}
                    </span>
                    <h3 style={{ margin: 0 }}>{sel.supplier_name}</h3>
                    <dl>
                      <dt>Bestelbon</dt>
                      <dd>{sel.po_nums.join(', ')}</dd>
                      <dt>Lading</dt>
                      <dd>{load(sel)}</dd>
                      <dt>Transporteur</dt>
                      <dd>{sel.carrier || '–'}</dd>
                      <dt>Nummerplaat</dt>
                      <dd>{sel.plate || '–'}</dd>
                      <dt>Status</dt>
                      <dd>
                        <span className={`badge dl-${sel.status}`}>{STATUS[sel.status]}</span>
                        {sel.arrived_at && <span className="muted small"> aangekomen {time(sel.arrived_at)}</span>}
                        {sel.unloaded_at && <span className="muted small"> · gelost {time(sel.unloaded_at)}</span>}
                      </dd>
                      {sel.remark && (
                        <>
                          <dt>Opmerking</dt>
                          <dd>{sel.remark}</dd>
                        </>
                      )}
                      <dt>Geboekt door</dt>
                      <dd className="small">{sel.created_by}</dd>
                    </dl>
                    <div className="buttons wrap">
                      <button onClick={() => save({ status: 'aangekomen' })} disabled={sel.status === 'aangekomen'}>
                        Aangekomen
                      </button>
                      <button className="ok" onClick={() => save({ status: 'gelost' })} disabled={sel.status === 'gelost'}>
                        Gelost
                      </button>
                      <button className="danger" onClick={() => save({ status: 'no_show' })} disabled={sel.status === 'no_show'}>
                        No-show
                      </button>
                      {sel.status !== 'gepland' && (
                        <button className="secondary" onClick={() => save({ status: 'gepland' })}>
                          Terug naar gepland
                        </button>
                      )}
                    </div>
                    {move && (
                      <form className="stack" onSubmit={submitMove}>
                        <h3 style={{ margin: '8px 0 0' }}>Verplaatsen</h3>
                        <div className="row">
                          <label>
                            Dag
                            <input type="date" value={move.day} onChange={(e) => setMove({ ...move, day: e.target.value })} required />
                          </label>
                          <label>
                            Uur
                            <select value={move.start} onChange={(e) => setMove({ ...move, start: e.target.value })}>
                              {[...new Set([...plan.times, move.start])].sort().map((t) => (
                                <option key={t}>{t}</option>
                              ))}
                            </select>
                          </label>
                          <label>
                            Poort
                            <select value={move.gate_id} onChange={(e) => setMove({ ...move, gate_id: Number(e.target.value) })}>
                              {plan.gates.map((g) => (
                                <option key={g.id} value={g.id}>
                                  {g.name}
                                </option>
                              ))}
                            </select>
                          </label>
                        </div>
                        <div className="buttons">
                          <button className="secondary">Verplaatsen</button>
                          <button type="button" className="danger" onClick={() => save({ status: 'geannuleerd' })}>
                            Annuleren
                          </button>
                        </div>
                      </form>
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

function SlotRow({
  time: t,
  gates,
  deliveries,
  selected,
  onSelect,
}: {
  time: string
  gates: api.Gate[]
  deliveries: api.Delivery[]
  selected: number | null
  onSelect: (id: number) => void
}) {
  return (
    <>
      <div className="dock-time">{t}</div>
      {gates.map((g) => {
        const here = deliveries.filter((d) => d.start === t && d.gate_id === g.id)
        const pal = here.reduce((s, d) => s + d.pallets, 0)
        const con = here.reduce((s, d) => s + d.containers, 0)
        return (
          <div key={g.id} className="dock-cell">
            {here.map((d) => (
              <button key={d.id} className={`dock-card dl-${d.status}${selected === d.id ? ' on' : ''}`} onClick={() => onSelect(d.id)}>
                <span className="dock-card-top">
                  <strong>{d.supplier_name}</strong>
                  <span className="small">{STATUS[d.status]}</span>
                </span>
                <span className="small">
                  {load(d)} · BB {d.po_nums.join(', ')}
                </span>
              </button>
            ))}
            <span className="dock-free small">
              {here.length === 0
                ? 'vrij'
                : `nog ${Math.max(0, g.max_pallets - pal)} pal${g.max_containers ? ` · ${Math.max(0, g.max_containers - con)} cont.` : ''}`}
            </span>
          </div>
        )
      })}
    </>
  )
}

const EMPTY_GATE: Omit<api.Gate, 'id'> = { name: '', kind: 'vrachtwagen', max_pallets: 26, max_containers: 0, position: 0, is_active: true }

function GatesAndHours() {
  const [gates, setGates] = useState<api.Gate[]>([])
  const [config, setConfig] = useState<api.DockConfig | null>(null)
  const [draft, setDraft] = useState(EMPTY_GATE)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    api.listGates().then(setGates, (err) => setError(errorText(err, 'Laden mislukt')))
    api.getDockConfig().then(setConfig, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])

  async function saveGate(g: api.Gate) {
    setError('')
    try {
      const s = await api.updateGate(g)
      setGates((all) => all.map((x) => (x.id === s.id ? s : x)))
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  async function addGate(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      const g = await api.createGate({ ...draft, position: gates.length + 1 })
      setGates((all) => [...all, g])
      setDraft(EMPTY_GATE)
    } catch (err) {
      setError(errorText(err, 'Toevoegen mislukt'))
    }
  }

  async function saveConfig(e: FormEvent) {
    e.preventDefault()
    if (!config) return
    setError('')
    setSaved(false)
    try {
      setConfig(await api.saveDockConfig(config))
      setSaved(true)
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  const days = new Set((config?.weekdays ?? '').match(/[1-7]/g) ?? [])
  const toggleDay = (n: string) => {
    if (!config) return
    const next = new Set(days)
    if (next.has(n)) next.delete(n)
    else next.add(n)
    setConfig({ ...config, weekdays: [...next].sort().join(',') })
  }

  return (
    <div className="columns">
      <div className="card stack">
        <h3>Poorten en capaciteit per slot</h3>
        <table>
          <thead>
            <tr>
              <th>Poort</th>
              <th>Type</th>
              <th>Max pal</th>
              <th>Max cont.</th>
              <th>Actief</th>
            </tr>
          </thead>
          <tbody>
            {gates.map((g) => (
              <tr key={g.id} className="static">
                <td>
                  <input value={g.name} onChange={(e) => setGates((all) => all.map((x) => (x.id === g.id ? { ...x, name: e.target.value } : x)))} onBlur={() => saveGate(g)} />
                </td>
                <td>
                  <select value={g.kind} onChange={(e) => saveGate({ ...g, kind: e.target.value as api.GateKind })}>
                    <option value="vrachtwagen">Vrachtwagen</option>
                    <option value="container">Container</option>
                    <option value="gemengd">Gemengd</option>
                  </select>
                </td>
                <td>
                  <input type="number" min={0} className="num" value={g.max_pallets} onChange={(e) => saveGate({ ...g, max_pallets: Number(e.target.value) })} />
                </td>
                <td>
                  <input type="number" min={0} className="num" value={g.max_containers} onChange={(e) => saveGate({ ...g, max_containers: Number(e.target.value) })} />
                </td>
                <td>
                  <input type="checkbox" checked={g.is_active} onChange={(e) => saveGate({ ...g, is_active: e.target.checked })} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <form className="row" onSubmit={addGate}>
          <label>
            Nieuwe poort
            <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="bv. Poort 1" required />
          </label>
          <label>
            Type
            <select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value as api.GateKind })}>
              <option value="vrachtwagen">Vrachtwagen</option>
              <option value="container">Container</option>
              <option value="gemengd">Gemengd</option>
            </select>
          </label>
          <label>
            Max pal
            <input type="number" min={0} className="num" value={draft.max_pallets} onChange={(e) => setDraft({ ...draft, max_pallets: Number(e.target.value) })} />
          </label>
          <label>
            Max cont.
            <input type="number" min={0} className="num" value={draft.max_containers} onChange={(e) => setDraft({ ...draft, max_containers: Number(e.target.value) })} />
          </label>
          <button>Toevoegen</button>
        </form>
        <p className="muted small">
          Een levering neemt plaats in op één poort en één slot. Zonder containers kiest de app eerst een poort zonder containerplaats,
          zodat de containerpoorten vrij blijven.
        </p>
      </div>
      {config && (
        <form className="card stack" onSubmit={saveConfig}>
          <h3>Uren en regels</h3>
          <div className="row">
            <label>
              Eerste slot
              <input type="time" value={config.day_start} onChange={(e) => setConfig({ ...config, day_start: e.target.value })} required />
            </label>
            <label>
              Einde
              <input type="time" value={config.day_end} onChange={(e) => setConfig({ ...config, day_end: e.target.value })} required />
            </label>
            <label>
              Slot (minuten)
              <input type="number" min={15} step={5} className="num" value={config.slot_minutes} onChange={(e) => setConfig({ ...config, slot_minutes: Number(e.target.value) })} />
            </label>
          </div>
          <label>
            Pauzes (geen slots), bv. 12:00-13:00
            <input value={config.breaks} onChange={(e) => setConfig({ ...config, breaks: e.target.value })} />
          </label>
          <div>
            <span className="small">Leverdagen</span>
            <div className="buttons wrap">
              {WEEKDAYS.map((w, i) => (
                <label key={w} className="check">
                  <input type="checkbox" checked={days.has(String(i + 1))} onChange={() => toggleDay(String(i + 1))} />
                  {w}
                </label>
              ))}
            </div>
          </div>
          <div className="row">
            <label>
              Boeken tot (dagen vooruit)
              <input type="number" min={1} className="num" value={config.days_ahead} onChange={(e) => setConfig({ ...config, days_ahead: Number(e.target.value) })} />
            </label>
            <label>
              Minstens (uren op voorhand)
              <input type="number" min={0} className="num" value={config.min_notice_hours} onChange={(e) => setConfig({ ...config, min_notice_hours: Number(e.target.value) })} />
            </label>
          </div>
          <label>
            Gesloten dagen (één per regel: datum en reden)
            <textarea value={config.closed_days} placeholder={'2026-12-25 Kerstmis\n2027-01-01 Nieuwjaar'} onChange={(e) => setConfig({ ...config, closed_days: e.target.value })} />
          </label>
          <div className="row">
            <button>Opslaan</button>
            {saved && <span className="muted">Opgeslagen</span>}
          </div>
        </form>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  )
}

export default function Deliveries() {
  const [segment, setTab] = useSegment(1)
  const tab = segment === 'poorten' ? 'gates' : 'planning'
  return (
    <div className="stack">
      <div className="subtabs">
        <button className={tab === 'planning' ? 'active' : ''} onClick={() => setTab(null)}>
          Poortplanning
        </button>
        <button className={tab === 'gates' ? 'active' : ''} onClick={() => setTab('poorten')}>
          Poorten en uren
        </button>
      </div>
      {tab === 'planning' ? <DayPlanning /> : <GatesAndHours />}
    </div>
  )
}
