import { useState, type DragEvent } from 'react'
import type * as api from '../api'
import Icon from '../Icon'
import { go } from '../nav'
import { DEPARTMENTS, StarButton, WidgetCard, useMyLayout, widgetsFor, type DeptKey } from '../widgets'
import { errorText } from './util'

type Ctx = { features: api.Features; user: api.User }

/** Mijn dashboard: de tegels die ik met de ster koos, in mijn volgorde. */
export default function Dashboard({ features, user }: Ctx) {
  const [layout, save] = useMyLayout()
  const [editing, setEditing] = useState(false)
  const [dragging, setDragging] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const [error, setError] = useState('')
  const available = widgetsFor({ features, user })
  const byId = new Map(available.map((w) => [w.id, w]))
  const shown = (layout ?? []).filter((id) => byId.has(id))

  function store(next: string[]) {
    setError('')
    save(next).catch((err) => setError(errorText(err, 'Bewaren mislukt')))
  }
  function move(id: string, to: number) {
    const rest = shown.filter((x) => x !== id)
    rest.splice(Math.max(0, Math.min(to, rest.length)), 0, id)
    store(rest)
  }
  function drop(e: DragEvent, target: string) {
    e.preventDefault()
    const id = dragging ?? e.dataTransfer.getData('text/plain')
    setDragging(null)
    setOver(null)
    if (!id || id === target) return
    move(id, shown.indexOf(target))
  }

  const depts = DEPARTMENTS.filter((d) => widgetsFor({ features, user }, d.key).length)

  return (
    <div className="stack dash">
      <div className="page-head">
        <h1 className="page-title">Mijn dashboard</h1>
        <div className="buttons">
          {editing ? (
            <button onClick={() => setEditing(false)}>Klaar</button>
          ) : (
            <button className="secondary" onClick={() => setEditing(true)}>
              <Icon name="aanpassen" /> Aanpassen
            </button>
          )}
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {editing && <p className="muted small">Sleep een tegel naar een andere plaats, of gebruik de pijltjes. Met het kruisje haal je een tegel weg. Hieronder voeg je tegels toe.</p>}
      {!layout && <p className="muted">Laden…</p>}
      {layout && shown.length === 0 && (
        <section className="card">
          <p>Je dashboard is nog leeg.</p>
          <p className="muted small">Open een afdeling en klik de ster bij een tegel, of klik Aanpassen om tegels te kiezen.</p>
        </section>
      )}
      <div className={`wgrid ${editing ? 'editing' : ''}`}>
        {shown.map((id, i) => {
          const w = byId.get(id)!
          return (
            <WidgetCard
              key={id}
              w={w}
              className={`${dragging === id ? 'dragging' : ''} ${over === id && dragging !== id ? 'drop' : ''}`}
              draggable={editing}
              onDragStart={(e) => {
                e.dataTransfer.setData('text/plain', id)
                e.dataTransfer.effectAllowed = 'move'
                setDragging(id)
              }}
              onDragEnd={() => {
                setDragging(null)
                setOver(null)
              }}
              onDragOver={(e) => {
                if (!editing) return
                e.preventDefault()
                setOver(id)
              }}
              onDrop={(e) => drop(e, id)}
              actions={
                editing ? (
                  <>
                    <span className="drag-grip" aria-hidden="true">
                      <Icon name="slepen" />
                    </span>
                    <button className="icon-btn" disabled={i === 0} onClick={() => move(id, i - 1)} aria-label={`${w.title} naar voor`} title="Naar voor">
                      <Icon name="links" />
                    </button>
                    <button className="icon-btn" disabled={i === shown.length - 1} onClick={() => move(id, i + 1)} aria-label={`${w.title} naar achter`} title="Naar achter">
                      <Icon name="rechts" />
                    </button>
                    <button className="icon-btn" onClick={() => store(shown.filter((x) => x !== id))} aria-label={`${w.title} weghalen`} title="Weghalen">
                      <Icon name="sluiten" />
                    </button>
                  </>
                ) : undefined
              }
            />
          )
        })}
      </div>
      {editing && (
        <section className="card stack">
          <h2>Tegels toevoegen</h2>
          {depts.map((d) => (
            <div key={d.key} className="stack small-gap">
              <div className="row spread">
                <strong>{d.label}</strong>
                <button className="link small" onClick={() => go(`/afdeling/${d.key}`)}>
                  Dashboard {d.label} openen
                </button>
              </div>
              <div className="w-pick">
                {widgetsFor({ features, user }, d.key as DeptKey).map((w) => {
                  const on = shown.includes(w.id)
                  return (
                    <label key={w.id} className={`chip ${on ? 'on' : ''}`}>
                      <input type="checkbox" checked={on} onChange={() => store(on ? shown.filter((x) => x !== w.id) : [...shown, w.id])} />
                      {w.title}
                      {w.size === 'blok' ? ' (lijst)' : ''}
                    </label>
                  )
                })}
              </div>
            </div>
          ))}
        </section>
      )}
    </div>
  )
}

/** Dashboard van één afdeling: al haar tegels; met de ster zet je er een op je eigen dashboard. */
export function DeptDashboard({ dept, features, user }: Ctx & { dept: DeptKey }) {
  const [layout, save] = useMyLayout()
  const [error, setError] = useState('')
  const label = DEPARTMENTS.find((d) => d.key === dept)?.label ?? dept
  const list = widgetsFor({ features, user }, dept)
  function toggle(id: string) {
    if (!layout) return
    setError('')
    save(layout.includes(id) ? layout.filter((x) => x !== id) : [...layout, id]).catch((err) => setError(errorText(err, 'Bewaren mislukt')))
  }
  return (
    <div className="stack dash">
      <div className="page-head">
        <h1 className="page-title">{label}</h1>
        <span className="muted small">
          Klik de <Icon name="ster" size={14} /> om een tegel op je eigen dashboard te zetten.
        </span>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="wgrid">
        {list.map((w) => (
          <WidgetCard key={w.id} w={w} actions={<StarButton on={!!layout?.includes(w.id)} onClick={() => toggle(w.id)} />} />
        ))}
      </div>
    </div>
  )
}
