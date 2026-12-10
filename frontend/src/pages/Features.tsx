import { useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import { errorText } from './util'

function Toggle({ on, onChange, title, disabled }: { on: boolean; onChange: () => void; title?: string; disabled?: boolean }) {
  return <input type="checkbox" className="tick" checked={on} onChange={onChange} title={title} disabled={disabled} />
}

export default function Features() {
  const [m, setM] = useState<api.FeatureMatrix | null>(null)
  const [error, setError] = useState('')
  const [group, setGroup] = useState('')

  const load = () => api.featureMatrix().then(setM, (err) => setError(errorText(err, 'Laden mislukt')))
  useEffect(() => {
    load()
  }, [])

  async function run(action: () => Promise<unknown>) {
    setError('')
    try {
      await action()
      await load()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  function addGroup(e: FormEvent) {
    e.preventDefault()
    const name = group.trim()
    if (!name || !m) return
    setGroup('')
    run(() => api.setGroupFeature(name, m.features[0].key, false))
  }

  if (!m) return <section className="card">{error ? <p className="error">{error}</p> : 'Laden…'}</section>
  const cols = [...m.features, ...m.departments]

  return (
    <section className="card stack wide">
      <h2>Functies</h2>
      <p className="muted">
        Vink per AD-groep of per gebruiker aan welke functies en afdelingen iemand krijgt. Een vinkje bij een gebruiker gaat voor
        op zijn groep ("eigen"). Wie bij een afdeling hoort, ziet haar dashboard en haar documenten in het archief; documenten
        zonder afdeling ziet iedereen met het archief. Beheerders zien altijd alles.
      </p>
      {error && <p className="error">{error}</p>}
      <div className="scroll-x">
        <table className="matrix">
          <thead>
            <tr>
              <th />
              <th colSpan={m.features.length} className="colgroup">
                Functies
              </th>
              <th colSpan={m.departments.length} className="colgroup dept">
                Afdelingen
              </th>
              <th />
            </tr>
            <tr>
              <th />
              {cols.map((f, i) => (
                <th key={f.key} className={`vert ${i === m.features.length ? 'first-dept' : ''}`}>
                  <span>{f.name}</span>
                </th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            <tr className="group static">
              <td colSpan={cols.length + 2}>AD-groepen</td>
            </tr>
            {m.groups.map((g) => (
              <tr key={g.group} className="static">
                <td>{g.label}</td>
                {cols.map((f, i) => (
                  <td key={f.key} className={i === m.features.length ? 'first-dept' : ''}>
                    <Toggle on={g.values[f.key]} onChange={() => run(() => api.setGroupFeature(g.group, f.key, !g.values[f.key]))} />
                  </td>
                ))}
                <td>
                  {g.group !== '*' && (
                    <button className="link small" onClick={() => run(() => api.removeFeatureGroup(g.group))}>
                      Weghalen
                    </button>
                  )}
                </td>
              </tr>
            ))}
            <tr className="static">
              <td colSpan={cols.length + 2}>
                <form className="row" onSubmit={addGroup}>
                  <input list="known-groups" placeholder="Naam van de AD-groep" value={group} onChange={(e) => setGroup(e.target.value)} />
                  <datalist id="known-groups">
                    {m.known_groups.map((g) => (
                      <option key={g} value={g} />
                    ))}
                  </datalist>
                  <button className="secondary">Groep toevoegen</button>
                </form>
              </td>
            </tr>
            <tr className="group static">
              <td colSpan={cols.length + 2}>Gebruikers (klik om een eigen keuze te maken)</td>
            </tr>
            {m.users.map((u) => (
              <tr key={u.id} className="static">
                <td>
                  {u.name}
                  <div className="muted small">{u.is_admin ? 'Beheerder: ziet alles' : u.groups.join(', ') || 'geen AD-groepen'}</div>
                </td>
                {cols.map((f, i) => {
                  const own = u.own[f.key]
                  const on = own ?? u.inherited[f.key]
                  return (
                    <td key={f.key} className={i === m.features.length ? 'first-dept' : ''}>
                      <Toggle
                        on={on}
                        disabled={u.is_admin}
                        title={u.is_admin ? 'Beheerders zien altijd alles' : undefined}
                        onChange={() => !u.is_admin && run(() => api.setUserFeature(u.id, f.key, !on))}
                      />
                      <div className="small">
                        {own === undefined ? (
                          <span className="muted">groep</span>
                        ) : (
                          <button className="link small" title="Terug naar de instelling van de groep" onClick={() => run(() => api.setUserFeature(u.id, f.key, null))}>
                            eigen ✕
                          </button>
                        )}
                      </div>
                    </td>
                  )
                })}
                <td />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        De AD-groepen van een gebruiker worden bijgewerkt telkens die zich aanmeldt. Een nieuwe functie verschijnt hier vanzelf als
        extra kolom.
      </p>
    </section>
  )
}
